# Douyin Download King

Douyin Download King 是一款面向 Windows 11 的便携式抖音作品下载器。程序只使用仓库内的自研抖音解析与下载引擎，不依赖 yt-dlp、FFmpeg、系统 Python 或 PATH。

## 功能

- 单作品下载：支持分享文本、短链接、视频和图集链接。
- 主页批量下载：支持用户主页链接、分享文本和 `sec_uid`，持续分页获取作品。
- SQLite 自动去重：记录保存在 `data/downloads.db`，已成功作品会跳过，文件缺失或失败作品会重新下载。
- 主页下载范围支持“下载全部作品”或“按时间范围下载”，时间格式支持 `YYYY-MM-DD` 和 `YYYY-MM-DD HH:mm:ss`。
- 主页必须先分析成功再开始下载；匿名接口受风控时会提示导入有效 `cookies.txt`。
- 单作品图集统一保存到 `{标题} [{作品ID}]` 独立文件夹。
- 评论采集：单作品和主页任务均可采集一级评论及可选二级回复。
- 支持无水印视频、图集图片、实况照片片段和封面。
- 支持最高、1080p、720p、540p 与最低画质选择。
- 支持 Netscape `cookies.txt`。
- 支持直连、HTTP、HTTPS、SOCKS4 和 SOCKS5 代理。
- 下载失败自动重试，使用临时文件和原子替换避免残缺文件。

## 便携运行

正式发行包解压后直接运行 `DouyinDownloadKing.exe`。所有可写内容均位于程序目录：

- `config/settings.json`：程序设置。
- `downloads/`：默认下载目录。
- `data/downloads.db`：作品下载状态和去重记录。

移动整个文件夹即可迁移程序。代理密码不会写入配置文件。

## 开发

需要 Python 3.12：

```powershell
python -m pip install -r requirements.txt
python -m pytest
python main.py
```

生成 Windows x64 目录式便携包：

```powershell
.\build_release.ps1
```

## 命名字段

支持 `{title}`、`{id}`、`{author}`、`{channel}`、`{platform}`、`{upload_date}`、`{download_date}`、`{type}`、`{index}`、`{asset}`。

## 使用说明

请只下载你有权保存和使用的内容，并遵守抖音服务条款、著作权规则和当地法律。网站接口变化或风控可能导致解析暂时失效。
