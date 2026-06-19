# AGENTS.md

## 项目目标

本仓库只实现 Windows 11 便携式抖音作品下载。保持自研引擎为唯一引擎，重点是稳定下载，不扩展到 YouTube、字幕、转码或媒体编辑。

## 架构边界

- `douyin.py` 负责抖音签名、作品解析、资源选择、重试和原子下载。
- `models.py` 只包含抖音下载需要的数据模型。
- `workers.py` 是 PySide6 后台线程适配层。
- `main_window.py` 负责单窗口下载流程。
- `settings_dialog.py` 仅管理 Cookie、代理和网络超时。
- `config/settings.json` 与 `downloads/` 必须保持在程序目录。

## 修改要求

- 不得引入 yt-dlp、FFmpeg、Deno、YouTube 或转码依赖。
- 不得修改参考项目 `F:\DuximpresaProject\Codex\video-download-king`。
- 网络下载必须先写 `.tmp`，校验完成后再原子替换。
- 取消或失败必须清理暂存目录和临时文件。
- SOCKS 代理必须通过 `aiohttp_socks.ProxyConnector`。
- 新行为需要离线测试；实时网络测试只能作为额外验收。

## 验证

```powershell
python -m pytest
python -m compileall -q main.py douyin_download_king tests
.\build_release.ps1
```
