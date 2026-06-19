# Douyin Download King

Douyin Download King 是一个面向 Windows 11 的独立便携式抖音下载器。它只使用项目内置的自研抖音解析与下载引擎，不依赖 yt-dlp、FFmpeg、系统 Python 或 PATH。

## 功能

- 支持抖音分享文本、短链接、视频和图集链接。
- 下载无水印视频、图集图片、实况照片片段和封面。
- 支持最高、1080p、720p、540p 与最低画质选择。
- 支持 Netscape `cookies.txt`。
- 支持直连、HTTP、HTTPS、SOCKS4 和 SOCKS5 代理。
- 下载失败自动重试，使用临时文件和原子替换避免残缺文件。
- 支持按作者昵称建立目录及自定义文件名模板。

## 便携运行

正式发行包解压后直接运行 `DouyinDownloadKing.exe`。所有可写内容都位于程序目录：

- `config/settings.json`：程序设置。
- `downloads/`：默认下载目录。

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

产物位于 `release/DouyinDownloadKing-v0.1.0-Windows-x64.zip`。

## 命名字段

支持 `{title}`、`{id}`、`{author}`、`{channel}`、`{platform}`、`{upload_date}`、`{download_date}`、`{type}`、`{index}`、`{asset}`。

## 使用说明

请只下载你有权保存和使用的内容，并遵守抖音服务条款、著作权规则和当地法律。网站接口变化可能导致解析暂时失效。
