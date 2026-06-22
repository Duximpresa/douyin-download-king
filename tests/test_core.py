from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from aiohttp_socks import ProxyConnector

from douyin_download_king.config import AppSettings, SettingsStore
from douyin_download_king.douyin import (
    DouyinService,
    load_netscape_cookies,
    resolve_douyin_output_dir,
    select_video_asset,
)
from douyin_download_king.models import (
    DouyinAsset,
    DouyinDownloadRequest,
    DouyinMediaInfo,
    ProxyConfig,
)
from douyin_download_king.platforms import extract_douyin_url, validate_douyin_url
from douyin_download_king.utils import render_filename_template, sanitize_filename, unique_path


VIDEO_URL = "https://www.douyin.com/video/7604129988555574538"


def test_share_text_and_douyin_url_validation() -> None:
    share = f"复制打开抖音，看看这个作品 {VIDEO_URL} 03/28"
    assert extract_douyin_url(share) == VIDEO_URL
    assert validate_douyin_url(share) == VIDEO_URL
    assert validate_douyin_url("v.douyin.com/abc/") == "https://v.douyin.com/abc/"
    with pytest.raises(ValueError):
        validate_douyin_url("https://www.douyin.com/user/example")
    with pytest.raises(ValueError):
        validate_douyin_url("https://live.douyin.com/123")


def test_cookie_file_filters_non_douyin_domains(tmp_path: Path) -> None:
    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text(
        "# Netscape HTTP Cookie File\n"
        ".douyin.com\tTRUE\t/\tFALSE\t2147483647\tttwid\tabc\n"
        ".example.com\tTRUE\t/\tFALSE\t2147483647\tignored\tvalue\n",
        encoding="utf-8",
    )
    assert load_netscape_cookies(str(cookie_file)) == {"ttwid": "abc"}
    with pytest.raises(ValueError):
        load_netscape_cookies(str(tmp_path / "missing.txt"))


def test_proxy_urls_password_and_socks_connector() -> None:
    proxy = ProxyConfig("socks5", "127.0.0.1", 1080, "user name", "p@ss")
    assert proxy.url() == "socks5://user%20name:p%40ss@127.0.0.1:1080/"
    assert proxy.persisted()["password"] == ""
    with pytest.raises(ValueError):
        ProxyConfig("http").url()

    async def check() -> None:
        connector, request_proxy = DouyinService._proxy_options(proxy.url())
        assert isinstance(connector, ProxyConnector)
        assert request_proxy is None
        await connector.close()

    asyncio.run(check())


def test_quality_selection_prefers_complete_non_watermarked_streams() -> None:
    assets = [
        DouyinAsset("video", ("watermarked",), width=720, height=495, watermarked=True),
        DouyinAsset("video", ("silent",), width=1920, height=1080, bitrate=3_000_000, codec="1080_1_1"),
        DouyinAsset("video", ("low",), width=960, height=540, bitrate=500_000, codec="low_540_0"),
        DouyinAsset("video", ("mid",), width=1280, height=720, bitrate=1_000_000, codec="normal_720_0"),
        DouyinAsset("video", ("high",), width=1920, height=1080, bitrate=2_000_000, codec="normal_1080_0"),
    ]
    assert select_video_asset(assets, "highest").urls == ("high",)
    assert select_video_asset(assets, "lowest").urls == ("low",)
    assert select_video_asset(assets, "720p").urls == ("mid",)


def test_detail_parses_video_gallery_live_photo_and_clean_urls() -> None:
    video = DouyinService._media_from_detail(
        VIDEO_URL,
        {
            "aweme_id": "7604129988555574538",
            "desc": "测试视频",
            "author": {"nickname": "作者"},
            "video": {
                "duration": 12_000,
                "origin_cover": {"url_list": ["https://cdn.example/cover.jpg"]},
                "bit_rate": [{
                    "bit_rate": 2_000_000,
                    "play_addr": {
                        "width": 1920,
                        "height": 1080,
                        "url_list": [
                            "https://cdn.example/playwm.mp4?watermark=1",
                            "https://cdn.example/clean.mp4",
                        ],
                    },
                }],
            },
        },
    )
    assert video.media_type == "video"
    assert video.duration == 12
    assert video.video_assets[0].urls[0].endswith("clean.mp4")

    gallery = DouyinService._media_from_detail(
        "https://www.douyin.com/note/7104586575937326343",
        {
            "aweme_id": "7104586575937326343",
            "desc": "测试图集",
            "image_post_info": {
                "images": [
                    {
                        "origin_image": {"url_list": ["https://cdn.example/01.jpg"]},
                        "video": {"play_addr_h264": {"url_list": ["https://cdn.example/01-live.mp4"]}},
                    },
                    {"display_image": {"url_list": ["https://cdn.example/02.webp"]}},
                ]
            },
        },
    )
    assert [(item.kind, item.index) for item in gallery.gallery_assets] == [
        ("image", 1),
        ("live_photo", 1),
        ("image", 2),
    ]


def test_signing_falls_back_to_xbogus(monkeypatch) -> None:
    service = DouyinService()
    monkeypatch.setattr(
        "douyin_download_king.douyin.BrowserFingerprintGenerator.generate_fingerprint",
        lambda _browser: (_ for _ in ()).throw(RuntimeError("A-Bogus unavailable")),
    )
    monkeypatch.setattr(
        service.xbogus,
        "build",
        lambda url: (f"{url}&X-Bogus=fallback", "token", "fallback-agent"),
    )
    url, user_agent = service._signed_url("/aweme/v1/web/aweme/detail/", {"aweme_id": "1"})
    assert "X-Bogus=fallback" in url
    assert user_agent == "fallback-agent"


def test_naming_paths_and_author_directory(tmp_path: Path) -> None:
    assert sanitize_filename('A<B>:"C"/D|?*') == "A_B___C__D___"
    existing = tmp_path / "video.mp4"
    existing.touch()
    assert unique_path(existing).name == "video (1).mp4"
    assert render_filename_template(
        "{title}-{author}-{type}-{index}-{asset}",
        {"title": "抖音", "author": "作者", "type": "图集", "index": "03", "asset": "图片"},
    ) == "抖音-作者-图集-03-图片"
    with pytest.raises(ValueError):
        render_filename_template("{unknown}", {})
    request = DouyinDownloadRequest(VIDEO_URL, tmp_path, classify_by_author=True)
    assert resolve_douyin_output_dir(request, "作/者").name == "作_者"
    gallery = DouyinMediaInfo(
        "https://www.douyin.com/note/1",
        "1",
        "图片标题",
        author="作者",
        media_type="gallery",
    )
    gallery_request = DouyinDownloadRequest(
        gallery.webpage_url,
        tmp_path,
        classify_by_author=True,
        media=gallery,
    )
    gallery_dir = resolve_douyin_output_dir(
        gallery_request, gallery.author, gallery
    )
    assert gallery_dir.parent.name == "作者"
    assert gallery_dir.name == "图片标题 [1]"
    homepage_gallery_request = DouyinDownloadRequest(
        gallery.webpage_url,
        tmp_path / "作者",
        source_type="homepage",
        media=gallery,
    )
    homepage_gallery_dir = resolve_douyin_output_dir(
        homepage_gallery_request, gallery.author, gallery
    )
    assert homepage_gallery_dir.parent.name == "作者"
    assert homepage_gallery_dir.name == "图片标题 [1]"


def test_settings_round_trip_and_corrupt_backup(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    settings = AppSettings(
        save_path="下载",
        proxy=ProxyConfig("http", "localhost", 7890, "u", "secret"),
        cookie_file="cookies.txt",
        timeout=45,
    )
    store.save(settings)
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["proxy"]["password"] == ""
    assert store.load().save_path == "下载"
    path.write_text("{broken", encoding="utf-8")
    assert store.load().save_path == "downloads"
    assert list(tmp_path.glob("settings.json.corrupt-*"))


def test_legacy_homepage_settings_migrate_to_download_mode(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "start_time": "2026-01-01",
                "end_time": "",
                "incremental_mode": True,
                "incremental_stop_count": 20,
            }
        ),
        encoding="utf-8",
    )
    assert SettingsStore(path).load().homepage_download_mode == "time"
    path.write_text(json.dumps({"incremental_mode": True}), encoding="utf-8")
    assert SettingsStore(path).load().homepage_download_mode == "all"
