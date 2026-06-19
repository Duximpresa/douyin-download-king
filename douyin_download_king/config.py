from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import ProxyConfig
from .paths import app_root, settings_path


@dataclass(slots=True)
class AppSettings:
    save_path: str = "downloads"
    classify_by_author: bool = False
    quality: str = "highest"
    filename_template: str = "{title} [{id}]"
    download_thumbnail: bool = False
    cookie_file: str = ""
    proxy: ProxyConfig = field(default_factory=ProxyConfig)
    timeout: int = 30

    @property
    def resolved_save_path(self) -> Path:
        path = Path(self.save_path)
        return path if path.is_absolute() else app_root() / path


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or settings_path()

    def load(self) -> AppSettings:
        if not self.path.exists():
            return AppSettings()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return AppSettings(
                save_path=data.get("save_path", "downloads"),
                classify_by_author=bool(data.get("classify_by_author", False)),
                quality=data.get("quality", "highest"),
                filename_template=data.get("filename_template", "{title} [{id}]"),
                download_thumbnail=bool(data.get("download_thumbnail", False)),
                cookie_file=data.get("cookie_file", ""),
                proxy=ProxyConfig(**data.get("proxy", {})),
                timeout=max(5, min(300, int(data.get("timeout", 30)))),
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
            shutil.copy2(self.path, backup)
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = asdict(settings)
        payload["proxy"] = settings.proxy.persisted()
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.path)
