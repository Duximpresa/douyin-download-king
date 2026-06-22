from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from douyin_download_king.comment_fetcher import CommentFetcher
from douyin_download_king.download_db import (
    DownloadDatabase,
    DownloadRecord,
    decode_paths,
    encode_paths,
)
from douyin_download_king.douyin import DouyinService
from douyin_download_king.homepage_fetcher import HomepageFetcher
from douyin_download_king.homepage_fetcher import HomepagePage
from douyin_download_king.homepage_download_service import HomepageDownloadService
from douyin_download_king.models import HomepageAnalysisResult, HomepageDownloadRequest
from douyin_download_king.time_filter import TimeRange, parse_time_value


class _UnusedSession:
    pass


def test_time_filter_formats_boundaries_and_validation() -> None:
    start = parse_time_value("2026-01-02")
    end = parse_time_value("2026-01-02", end_of_day=True)
    assert start is not None and end is not None and end - start == 86399
    time_range = TimeRange.from_text("2026-01-02", "2026-01-03")
    assert time_range.classify(start) == "include"
    assert time_range.classify(start - 1) == "skip_too_old"
    assert time_range.classify(parse_time_value("2026-01-04")) == "skip_too_new"
    assert TimeRange.from_text("2026-01-02 12:30:00", "").start is not None
    with pytest.raises(ValueError):
        TimeRange.from_text("2026/01/02", "")
    with pytest.raises(ValueError):
        TimeRange.from_text("2026-02-01", "2026-01-01")


def test_download_database_status_and_file_checks(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "downloads.db"
    media = tmp_path / "video.mp4"
    media.write_bytes(b"ok")
    database = DownloadDatabase(db_path)
    database.upsert(
        DownloadRecord(
            aweme_id="1",
            status="downloaded",
            file_path=encode_paths([media]),
            author_name="作者",
        )
    )
    should_download, reason = database.should_download("1")
    assert not should_download and reason == "downloaded"
    record = database.get("1")
    assert record is not None
    assert decode_paths(record.file_path) == [media.resolve()]

    media.unlink()
    should_download, reason = database.should_download("1")
    assert should_download and reason == "missing_files"

    database.upsert(DownloadRecord(aweme_id="2", status="failed"))
    assert database.should_download("2", retry_failed=False) == (False, "failed")
    assert database.should_download("2", retry_failed=True) == (True, "retry_failed")

    database.upsert(DownloadRecord(aweme_id="3", status="skipped"))
    assert database.should_download("3") == (True, "reevaluate_skipped")
    journal = database.connection.execute("PRAGMA journal_mode").fetchone()[0]
    assert str(journal).lower() == "wal"
    database.close()


def test_homepage_input_accepts_url_share_text_and_sec_uid() -> None:
    service = DouyinService()
    fetcher = HomepageFetcher(
        service,
        _UnusedSession(),  # type: ignore[arg-type]
        {},
        None,
        lambda _text: None,
    )
    sec_uid = "MS4wLjABAAAAexample_sec_uid"
    assert asyncio.run(fetcher.resolve(sec_uid)).sec_uid == sec_uid
    assert (
        asyncio.run(fetcher.resolve(f"https://www.douyin.com/user/{sec_uid}")).sec_uid
        == sec_uid
    )
    share = f"复制打开抖音，看看主页 https://www.douyin.com/user/{sec_uid} 01/02"
    assert asyncio.run(fetcher.resolve(share)).sec_uid == sec_uid
    with pytest.raises(ValueError):
        asyncio.run(fetcher.resolve("not a homepage"))


def test_homepage_analysis_returns_profile_and_cached_first_page() -> None:
    class _AnalyzableFetcher(HomepageFetcher):
        async def resolve(self, source):
            from douyin_download_king.homepage_fetcher import HomepageIdentity

            return HomepageIdentity("sec-1", source)

        async def get_profile(self, _sec_uid):
            return {
                "sec_uid": "sec-1",
                "uid": "uid-1",
                "nickname": "作者",
                "aweme_count": 42,
            }

        async def get_page(self, _sec_uid, _cursor=0, _count=20):
            return HomepagePage(
                [{"aweme_id": "1"}], has_more=True, max_cursor=123
            )

    fetcher = _AnalyzableFetcher(
        DouyinService(),
        _UnusedSession(),  # type: ignore[arg-type]
        {"ttwid": "valid"},
        None,
        lambda _text: None,
    )
    result = asyncio.run(fetcher.analyze("https://www.douyin.com/user/sec-1"))
    assert result.author_name == "作者"
    assert result.aweme_count == 42
    assert result.first_page_items == [{"aweme_id": "1"}]
    assert result.first_page_cursor == 123


class _FakeCommentFetcher(CommentFetcher):
    def __init__(self, pages, replies=None):
        self.pages = list(pages)
        self.reply_pages = list(replies or [])
        self.on_log = lambda _text: None
        self.service = DouyinService()
        self.session = _UnusedSession()
        self.cookies = {}
        self.proxy = None

    async def _comment_page(self, _aweme_id: str, _cursor: int):
        return self.pages.pop(0) if self.pages else {"comments": [], "has_more": 0}

    async def _request_json(self, _path: str, _params: dict[str, str]):
        return (
            self.reply_pages.pop(0)
            if self.reply_pages
            else {"comments": [], "has_more": 0}
        )


def test_comment_collection_paginates_replies_limits_and_saves_atomically(
    tmp_path: Path,
) -> None:
    fetcher = _FakeCommentFetcher(
        [
            {
                "comments": [
                    {
                        "cid": "c1",
                        "text": "一级",
                        "reply_comment_total": 1,
                        "user": {"uid": "u1", "sec_uid": "s1", "nickname": "甲"},
                    },
                    {"cid": "c1", "text": "重复"},
                ],
                "has_more": 1,
                "cursor": 10,
            },
            {
                "comments": [{"cid": "c2", "text": "第二条"}],
                "has_more": 0,
            },
        ],
        replies=[
            {
                "comments": [{"cid": "r1", "text": "回复"}],
                "has_more": 1,
                "cursor": 5,
            },
            {
                "comments": [{"cid": "r2", "text": "回复二"}],
                "has_more": 0,
            },
        ],
    )
    path = asyncio.run(
        fetcher.collect_and_save(
            "aweme-1", tmp_path, include_replies=True, max_comments=2
        )
    )
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["count"] == 2
    assert [item["comment_id"] for item in payload["comments"]] == ["c1", "c2"]
    assert [item["comment_id"] for item in payload["comments"][0]["replies"]] == [
        "r1",
        "r2",
    ]
    assert not list(tmp_path.glob("*.tmp"))


class _FakeHomepageFetcher:
    pages: list[HomepagePage] = []

    def __init__(self, *_args, **_kwargs):
        self._pages = list(self.pages)

    async def resolve(self, _source):
        from douyin_download_king.homepage_fetcher import HomepageIdentity

        return HomepageIdentity("sec-test", "https://www.douyin.com/user/sec-test")

    async def get_profile(self, _sec_uid):
        return {"nickname": "测试作者", "sec_uid": "sec-test"}

    async def get_page(self, _sec_uid, _cursor=0, _count=20):
        return self._pages.pop(0)


def _analysis(items, *, has_more=False, cursor=0):
    return HomepageAnalysisResult(
        source="sec-test",
        resolved_url="https://www.douyin.com/user/sec-test",
        sec_uid="sec-test",
        author_name="测试作者",
        aweme_count=len(items),
        first_page_items=items,
        first_page_has_more=has_more,
        first_page_cursor=cursor,
    )


def _aweme(aweme_id: str, create_time: int, *, pinned: bool = False):
    return {
        "aweme_id": aweme_id,
        "desc": f"作品-{aweme_id}",
        "create_time": create_time,
        "is_top": int(pinned),
        "author": {
            "uid": "uid-test",
            "sec_uid": "sec-test",
            "nickname": "测试作者",
        },
        "video": {
            "duration": 1000,
            "play_addr": {"url_list": [f"https://example.com/{aweme_id}.mp4"]},
        },
    }


def test_homepage_all_mode_keeps_paging_past_downloaded_items(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "downloads.db"
    existing_dir = tmp_path / "existing"
    existing_dir.mkdir()
    database = DownloadDatabase(db_path)
    for aweme_id in ("1", "2", "3", "4"):
        path = existing_dir / f"{aweme_id}.mp4"
        path.write_bytes(b"ok")
        database.upsert(
            DownloadRecord(
                aweme_id=aweme_id,
                status="downloaded",
                file_path=encode_paths([path]),
            )
        )
    database.close()

    _FakeHomepageFetcher.pages = [
        HomepagePage([_aweme("4", 50)], has_more=False, max_cursor=99)
    ]
    monkeypatch.setattr(
        "douyin_download_king.homepage_download_service.HomepageFetcher",
        _FakeHomepageFetcher,
    )
    service = HomepageDownloadService(db_path)
    result = service.run(
        HomepageDownloadRequest(
            source="sec-test",
            output_dir=tmp_path / "output",
            download_mode="all",
            analysis=_analysis(
                [_aweme("1", 300), _aweme("2", 200), _aweme("3", 100)],
                has_more=True,
                cursor=99,
            ),
        ),
        lambda _progress: None,
        lambda _log: None,
    )
    assert result.discovered == 4
    assert result.skipped == 4
    assert result.downloaded == 0


def test_homepage_time_filter_download_and_comment_failure_are_independent(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "downloads.db"
    in_range = parse_time_value("2026-01-15")
    too_new = parse_time_value("2026-02-15")
    assert in_range is not None and too_new is not None
    items = [_aweme("new", too_new), _aweme("ok", in_range)]
    _FakeHomepageFetcher.pages = []
    monkeypatch.setattr(
        "douyin_download_king.homepage_download_service.HomepageFetcher",
        _FakeHomepageFetcher,
    )

    async def fake_download(_self, request, on_progress, _on_log):
        path = request.output_dir / f"{request.media.media_id}.mp4"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"media")
        return [path]

    async def failed_comments(*_args, **_kwargs):
        raise RuntimeError("comment blocked")

    monkeypatch.setattr(DouyinService, "_download", fake_download)
    monkeypatch.setattr(
        "douyin_download_king.homepage_download_service.CommentFetcher.collect_and_save",
        failed_comments,
    )
    logs: list[str] = []
    result = HomepageDownloadService(db_path).run(
        HomepageDownloadRequest(
            source="sec-test",
            output_dir=tmp_path / "output",
            download_mode="time",
            start_time="2026-01-01",
            end_time="2026-01-31",
            collect_comments=True,
            analysis=_analysis(items),
        ),
        lambda _progress: None,
        logs.append,
    )
    assert result.discovered == 2
    assert result.time_skipped == 1
    assert result.downloaded == 1
    assert result.failed == 0
    assert result.file_success == 1
    assert result.file_failed == 1
    assert any("评论采集失败" in line for line in logs)

    database = DownloadDatabase(db_path)
    assert database.get("new").status == "skipped"
    downloaded = database.get("ok")
    assert downloaded is not None
    assert downloaded.status == "downloaded"
    assert "评论采集失败" in downloaded.error_message
    assert database.files_exist(downloaded)
    database.close()


def test_homepage_later_page_failure_returns_partial_result(
    tmp_path: Path, monkeypatch
) -> None:
    class _FailingFetcher(_FakeHomepageFetcher):
        async def get_page(self, *_args, **_kwargs):
            raise RuntimeError("page blocked")

    monkeypatch.setattr(
        "douyin_download_king.homepage_download_service.HomepageFetcher",
        _FailingFetcher,
    )
    existing = tmp_path / "existing.mp4"
    existing.write_bytes(b"ok")
    database = DownloadDatabase(tmp_path / "downloads.db")
    database.upsert(
        DownloadRecord(
            aweme_id="1",
            status="downloaded",
            file_path=encode_paths([existing]),
        )
    )
    database.close()
    result = HomepageDownloadService(tmp_path / "downloads.db").run(
        HomepageDownloadRequest(
            source="sec-test",
            output_dir=tmp_path / "output",
            analysis=_analysis([_aweme("1", 100)], has_more=True, cursor=10),
        ),
        lambda _progress: None,
        lambda _text: None,
    )
    assert not result.success
    assert result.error_category == "部分完成"
    assert result.skipped == 1


class _EmptyResponse:
    status = 200

    async def read(self):
        return b""

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


class _EmptySession:
    def get(self, *_args, **_kwargs):
        return _EmptyResponse()


def test_homepage_empty_200_explains_cookie_requirement() -> None:
    fetcher = HomepageFetcher(
        DouyinService(),
        _EmptySession(),  # type: ignore[arg-type]
        {},
        None,
        lambda _text: None,
    )
    with pytest.raises(RuntimeError, match="Netscape cookies.txt"):
        asyncio.run(fetcher._request_json("/test", {}, max_retries=1))


def test_homepage_empty_200_reports_stale_cookie_and_missing_names() -> None:
    fetcher = HomepageFetcher(
        DouyinService(),
        _EmptySession(),  # type: ignore[arg-type]
        {"msToken": "token"},
        None,
        lambda _text: None,
    )
    with pytest.raises(RuntimeError, match="ttwid"):
        asyncio.run(fetcher._request_json("/test", {}, max_retries=1))
