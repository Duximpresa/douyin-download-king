from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from douyin_download_king.douyin import DouyinService
from douyin_download_king.errors import ProcessCancelled
from douyin_download_king.models import (
    DouyinAsset,
    DouyinDownloadRequest,
    DouyinMediaInfo,
)


class FakeContent:
    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks

    async def iter_chunked(self, _size: int):
        for chunk in self.chunks:
            yield chunk


class FakeResponse:
    def __init__(
        self,
        status: int,
        chunks: list[bytes],
        length: int | None,
        content_type: str = "video/mp4",
    ) -> None:
        self.status = status
        self.content = FakeContent(chunks)
        self.content_length = length
        self.headers = {"Content-Type": content_type}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


class FakeSession:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = responses
        self.calls = 0

    def get(self, _url: str, proxy=None):
        response = self.responses[min(self.calls, len(self.responses) - 1)]
        self.calls += 1
        return response


def run_asset(
    tmp_path: Path,
    session: FakeSession,
    *,
    cancelled: bool = False,
) -> Path:
    service = DouyinService()
    service.cancelled = cancelled
    return asyncio.run(
        service._download_asset(
            session,
            DouyinAsset("video", ("https://cdn.example/video.mp4",), extension=".mp4"),
            tmp_path / "video.mp4",
            None,
            0,
            1,
            lambda _progress: None,
            lambda _message: None,
        )
    )


def test_unknown_length_download_is_atomically_saved(tmp_path: Path) -> None:
    path = run_asset(tmp_path, FakeSession([FakeResponse(200, [b"abc", b"def"], None)]))
    assert path.read_bytes() == b"abcdef"
    assert not list(tmp_path.glob("*.tmp"))


def test_length_mismatch_retries_then_uses_next_response(tmp_path: Path, monkeypatch) -> None:
    async def no_sleep(_delay: int) -> None:
        return None

    monkeypatch.setattr("douyin_download_king.douyin.asyncio.sleep", no_sleep)
    session = FakeSession([
        FakeResponse(200, [b"bad"], 10),
        FakeResponse(200, [b"good"], 4),
    ])
    path = run_asset(tmp_path, session)
    assert path.read_bytes() == b"good"
    assert session.calls == 2
    assert not list(tmp_path.glob("*.tmp"))


def test_cancel_removes_temporary_file(tmp_path: Path) -> None:
    with pytest.raises(ProcessCancelled):
        run_asset(tmp_path, FakeSession([FakeResponse(200, [b"data"], 4)]), cancelled=True)
    assert not list(tmp_path.glob("*.tmp"))


def test_gallery_partial_failure_keeps_completed_files(tmp_path: Path, monkeypatch) -> None:
    media = DouyinMediaInfo(
        "https://www.douyin.com/note/1",
        "1",
        "图集",
        author="作者",
        media_type="gallery",
        gallery_assets=[
            DouyinAsset("image", ("ok",), index=1),
            DouyinAsset("image", ("fail",), index=2),
        ],
    )
    request = DouyinDownloadRequest(
        media.webpage_url,
        tmp_path,
        filename_template="{title}-{index}",
        media=media,
    )
    service = DouyinService()

    async def fake_download(_session, asset, path, *_args):
        if asset.urls == ("fail",):
            raise RuntimeError("simulated failure")
        path.write_bytes(b"image")
        return path

    monkeypatch.setattr(service, "_download_asset", fake_download)
    logs: list[str] = []
    files = asyncio.run(service._download(request, lambda _progress: None, logs.append))
    assert len(files) == 1
    assert files[0].read_bytes() == b"image"
    assert files[0].parent.name == "图集 [1]"
    assert service.file_success_count == 1
    assert service.file_failure_count == 1
    assert any("部分完成" in line for line in logs)
    assert not list(tmp_path.glob(".ddk-*"))


@pytest.mark.parametrize("image_count", [1, 2])
def test_homepage_gallery_uses_per_work_folder(
    tmp_path: Path, monkeypatch, image_count: int
) -> None:
    media = DouyinMediaInfo(
        "https://www.douyin.com/note/88",
        "88",
        "主页图片作品",
        author="作者",
        media_type="gallery",
        gallery_assets=[
            DouyinAsset("image", (f"image-{index}",), index=index)
            for index in range(1, image_count + 1)
        ],
    )
    request = DouyinDownloadRequest(
        media.webpage_url,
        tmp_path / "作者",
        source_type="homepage",
        media=media,
    )
    service = DouyinService()

    async def fake_download(_session, _asset, path, *_args):
        path.write_bytes(b"image")
        return path

    monkeypatch.setattr(service, "_download_asset", fake_download)
    files = asyncio.run(service._download(request, lambda _progress: None, lambda _log: None))

    assert len(files) == image_count
    assert {path.parent.name for path in files} == {"主页图片作品 [88]"}
    assert all(path.parent.parent.name == "作者" for path in files)
