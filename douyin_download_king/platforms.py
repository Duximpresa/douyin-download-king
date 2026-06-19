from __future__ import annotations

import re
from urllib.parse import urlparse


DOUYIN_URL_RE = re.compile(
    r"(?:(?:https?://)?(?:www\.)?(?:douyin\.com|v\.douyin\.com|"
    r"v\.iesdouyin\.com|iesdouyin\.com)/[^\s]+)",
    re.IGNORECASE,
)


def extract_douyin_url(text: str) -> str | None:
    match = DOUYIN_URL_RE.search((text or "").strip())
    if not match:
        return None
    url = match.group(0).rstrip("，。！？、；：.;:!?)]}>'\"")
    return url if "://" in url else f"https://{url}"


def validate_douyin_url(text: str) -> str:
    url = extract_douyin_url(text)
    if not url:
        raise ValueError("未找到有效的抖音作品链接")
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if not (
        host == "douyin.com"
        or host.endswith(".douyin.com")
        or host.endswith(".iesdouyin.com")
    ):
        raise ValueError("仅支持抖音链接")
    if host in {"v.douyin.com", "v.iesdouyin.com", "iesdouyin.com"}:
        return url
    if re.search(r"/(?:video|note|gallery|slides)/\d+", parsed.path):
        return url
    if re.search(r"[?&]modal_id=\d+", url):
        return url
    raise ValueError("仅支持抖音单视频或图集作品")
