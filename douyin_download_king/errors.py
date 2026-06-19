from __future__ import annotations


class ProcessCancelled(RuntimeError):
    """Raised when the current analysis or download is cancelled."""


def categorize_error(text: str) -> str:
    lowered = text.lower()
    if "任务已取消" in text or "cancelled" in lowered or "canceled" in lowered:
        return "已取消"
    if "no space left" in lowered or "磁盘空间" in text:
        return "磁盘空间"
    if "proxy" in lowered or "socks" in lowered or "代理" in text:
        return "代理"
    if "cookie" in lowered or "登录" in text:
        return "Cookie/登录"
    if "timed out" in lowered or "timeout" in lowered or "network" in lowered:
        return "网络"
    if "http" in lowered:
        return "网络"
    return "下载错误"
