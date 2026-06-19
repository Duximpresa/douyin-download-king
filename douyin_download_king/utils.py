from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path


INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
TEMPLATE_FIELDS = {
    "title",
    "id",
    "channel",
    "author",
    "platform",
    "upload_date",
    "download_date",
    "type",
    "index",
    "asset",
}
TEMPLATE_TOKEN = re.compile(r"\{([a-z_]+)\}")


def sanitize_filename(value: str, max_length: int = 180) -> str:
    value = INVALID_FILENAME.sub("_", value).strip().rstrip(". ")
    value = re.sub(r"\s+", " ", value)
    return (value or "未命名作品")[:max_length].rstrip(". ")


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    index = 1
    while True:
        candidate = path.with_name(f"{path.stem} ({index}){path.suffix}")
        if not candidate.exists():
            return candidate
        index += 1


def _display_date(value: str) -> str:
    if len(value) == 8 and value.isdigit():
        return f"{value[:4]}-{value[4:6]}-{value[6:]}"
    return value


def render_filename_template(template: str, values: dict[str, str]) -> str:
    unknown = set(TEMPLATE_TOKEN.findall(template)) - TEMPLATE_FIELDS
    if unknown:
        raise ValueError(f"未知命名字段：{', '.join(sorted(unknown))}")
    data = {key: values.get(key, "") for key in TEMPLATE_FIELDS}
    data["author"] = data["author"] or data["channel"]
    data["channel"] = data["channel"] or data["author"]
    data["upload_date"] = _display_date(data["upload_date"])
    data["download_date"] = data["download_date"] or datetime.now().strftime("%Y-%m-%d")
    rendered = TEMPLATE_TOKEN.sub(lambda match: data.get(match.group(1), ""), template)
    return sanitize_filename(rendered)
