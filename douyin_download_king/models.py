from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote


@dataclass(slots=True)
class ProxyConfig:
    scheme: Literal["direct", "http", "https", "socks4", "socks5"] = "direct"
    host: str = ""
    port: int | None = None
    username: str = ""
    password: str = ""

    def url(self) -> str | None:
        if self.scheme == "direct":
            return None
        if not self.host or not self.port:
            raise ValueError("代理主机和端口不能为空")
        auth = ""
        if self.username:
            auth = quote(self.username, safe="")
            if self.password:
                auth += f":{quote(self.password, safe='')}"
            auth += "@"
        return f"{self.scheme}://{auth}{self.host}:{self.port}/"

    def persisted(self) -> dict[str, Any]:
        data = asdict(self)
        data["password"] = ""
        return data


@dataclass(slots=True)
class TaskProgress:
    stage: str
    total_percent: float | None = None
    stage_percent: float | None = None
    stage_indeterminate: bool = False
    current_item: str = ""
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    message: str = ""


@dataclass(slots=True)
class TaskResult:
    success: bool
    message: str
    output_files: list[Path] = field(default_factory=list)
    error_category: str = ""
    work_success: int = 0
    work_failed: int = 0
    file_success: int = 0
    file_failed: int = 0


@dataclass(slots=True, frozen=True)
class DouyinAsset:
    kind: Literal["video", "image", "live_photo", "cover"]
    urls: tuple[str, ...]
    index: int = 0
    width: int | None = None
    height: int | None = None
    bitrate: int | None = None
    codec: str = ""
    extension: str = ""
    watermarked: bool = False
    uri: str = ""


@dataclass(slots=True)
class DouyinMediaInfo:
    webpage_url: str
    media_id: str
    title: str
    author: str = ""
    author_id: str = ""
    sec_uid: str = ""
    create_time: int | None = None
    upload_date: str = ""
    duration: float | None = None
    thumbnail: str = ""
    media_type: Literal["video", "gallery"] = "video"
    video_assets: list[DouyinAsset] = field(default_factory=list)
    gallery_assets: list[DouyinAsset] = field(default_factory=list)
    cover_asset: DouyinAsset | None = None


@dataclass(slots=True)
class DouyinDownloadRequest:
    url: str
    output_dir: Path
    quality: Literal["highest", "1080p", "720p", "540p", "lowest"] = "highest"
    filename_template: str = "{title} [{id}]"
    classify_by_author: bool = False
    cookie_file: str = ""
    proxy: ProxyConfig = field(default_factory=ProxyConfig)
    timeout: int = 30
    download_thumbnail: bool = False
    collect_comments: bool = False
    include_comment_replies: bool = False
    max_comments: int = 500
    source_type: Literal["single", "homepage"] = "single"
    media: DouyinMediaInfo | None = None


@dataclass(slots=True)
class HomepageDownloadRequest:
    source: str
    output_dir: Path
    quality: Literal["highest", "1080p", "720p", "540p", "lowest"] = "highest"
    filename_template: str = "{title} [{id}]"
    cookie_file: str = ""
    proxy: ProxyConfig = field(default_factory=ProxyConfig)
    timeout: int = 30
    download_thumbnail: bool = False
    download_mode: Literal["all", "time"] = "all"
    start_time: str = ""
    end_time: str = ""
    collect_comments: bool = False
    include_comment_replies: bool = False
    max_comments: int = 500
    analysis: HomepageAnalysisResult | None = None


@dataclass(slots=True)
class HomepageAnalysisResult:
    source: str
    resolved_url: str
    sec_uid: str
    author_name: str = ""
    author_id: str = ""
    aweme_count: int | None = None
    first_page_items: list[dict[str, Any]] = field(default_factory=list)
    first_page_has_more: bool = False
    first_page_cursor: int = 0


@dataclass(slots=True)
class HomepageProgress:
    stage: str
    discovered: int = 0
    downloaded: int = 0
    skipped: int = 0
    time_skipped: int = 0
    failed: int = 0
    file_success: int = 0
    file_failed: int = 0
    current_item: str = ""
    total_percent: float | None = None
    stage_percent: float | None = None
    stage_indeterminate: bool = False
    message: str = ""


@dataclass(slots=True)
class HomepageResult:
    success: bool
    message: str
    discovered: int = 0
    downloaded: int = 0
    skipped: int = 0
    time_skipped: int = 0
    failed: int = 0
    file_success: int = 0
    file_failed: int = 0
    output_files: list[Path] = field(default_factory=list)
    error_category: str = ""
