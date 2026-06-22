from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_release_uses_onedir_and_required_portable_directories() -> None:
    script = (ROOT / "build_release.ps1").read_text(encoding="utf-8")
    spec = (ROOT / "DouyinDownloadKing.spec").read_text(encoding="utf-8")
    assert "DouyinDownloadKing.spec" in script
    assert "COLLECT(" in spec
    assert '"config"' in script
    assert '"downloads"' in script
    assert '"data"' in script
    assert "Start-Process" in script


def test_project_contains_no_removed_engine_or_transcode_references() -> None:
    source_files = list((ROOT / "douyin_download_king").rglob("*.py"))
    text = "\n".join(path.read_text(encoding="utf-8") for path in source_files).lower()
    forbidden = ("yt-dlp", "yt_dlp", "ffmpeg", "ffprobe", "deno", "transcode", "subtitle")
    for token in forbidden:
        assert token not in text


def test_runtime_dependencies_are_self_contained_python_packages() -> None:
    requirements = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "pyside6" in requirements
    assert "pyinstaller" in requirements
    assert "aiohttp" in requirements
    assert "gmssl" in requirements
    assert "yt-dlp" not in requirements
    assert "ffmpeg" not in requirements
