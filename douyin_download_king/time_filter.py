from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from typing import Literal


TimeDecision = Literal["include", "skip_too_new", "skip_too_old"]
_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d")


def parse_time_value(value: str, *, end_of_day: bool = False) -> int | None:
    text = (value or "").strip()
    if not text:
        return None
    for date_format in _FORMATS:
        try:
            parsed = datetime.strptime(text, date_format)
            if date_format == "%Y-%m-%d" and end_of_day:
                parsed = datetime.combine(parsed.date(), time(23, 59, 59))
            return int(parsed.timestamp())
        except ValueError:
            continue
    raise ValueError(f"时间格式无效：{text}，请使用 YYYY-MM-DD 或 YYYY-MM-DD HH:mm:ss")


@dataclass(slots=True, frozen=True)
class TimeRange:
    start: int | None = None
    end: int | None = None

    @classmethod
    def from_text(cls, start_time: str, end_time: str) -> "TimeRange":
        result = cls(
            parse_time_value(start_time),
            parse_time_value(end_time, end_of_day=True),
        )
        if result.start is not None and result.end is not None and result.start > result.end:
            raise ValueError("开始时间不能晚于结束时间")
        return result

    def classify(self, create_time: int | None) -> TimeDecision:
        if not create_time:
            return "include"
        if self.start is not None and create_time < self.start:
            return "skip_too_old"
        if self.end is not None and create_time > self.end:
            return "skip_too_new"
        return "include"
