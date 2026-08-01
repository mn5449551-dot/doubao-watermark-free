# 豆包无水印下载

一个面向自有或已获授权素材的本地工具：粘贴豆包 PC 端 `thread` 分享链接，解析、预览并下载原始图片或无水印视频。

![网页使用示例](doubao_watermark_free/static/assets/tutorial/step-4-confirm-download.jpg)

## 功能

- 解析豆包 PC `thread` 图片和视频分享链接
- 网页预览、多资源切换和下载
- 支持媒体流式代理、Range 请求与视频封面生成
- 提供命令行入口、FastAPI 网页服务和契约测试

当前不支持网页端的手机 `video-sharing` 链接。下载地址通常有时效，建议现解析、现下载。

## 使用边界

仅用于你自己生成或已获授权使用的素材。请遵守豆包服务条款和所在地法律，不要用于第三方素材、权限绕过、批量滥用或其他侵权场景。本项目与豆包、字节跳动无隶属或官方合作关系。

## 安装

需要 Python 3.11+。网页生成视频封面还需要系统已安装 `ffmpeg`。

```bash
git clone https://github.com/mn5449551-dot/doubao-watermark-free.git
cd doubao-watermark-free
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 视频解码器

视频解析依赖官方客户端中的 ARM64 `libvideodec.so`。该第三方二进制不在本仓库中分发；请仅从你合法取得的兼容官方客户端中获取，并放到：

```text
doubao_watermark_free/vendor/ttsdk-ttplayer_standard-1.21.1.9/arm64-v8a/libvideodec.so
```

已验证版本的 SHA-256：

```text
a4dd305ebaaac4d72c574ebe70fae6f35af1bd6429df0dab26b82be9723df4a9
```

也可以通过环境变量指定其他本地路径：

```bash
export DOUBAO_VIDEODEC_PATH='/path/to/libvideodec.so'
```

没有解码器时，图片解析仍可使用，视频解析会给出缺少文件的错误。

## 启动网页

```bash
PYTHONPATH=. uvicorn doubao_watermark_free.app:app \
  --host 127.0.0.1 \
  --port 8765
```

然后打开 `http://127.0.0.1:8765`。

## 命令行

解析任意受支持的 `thread` 链接：

```bash
PYTHONPATH=. python -m doubao_watermark_free.cli parse \
  'https://www.doubao.com/thread/你的分享链接'
```

下载视频：

```bash
PYTHONPATH=. python -m doubao_watermark_free.cli download-video \
  'https://www.doubao.com/thread/你的分享链接' \
  -o downloads
```

解析图片：

```bash
PYTHONPATH=. python -m doubao_watermark_free.cli parse-image \
  'https://www.doubao.com/thread/你的分享链接'
```

代码还保留了需要登录 Cookie 的 `video-sharing` 调试入口。Cookie 属于敏感凭证，只应通过当前终端临时传入，切勿写进代码、截图、日志或提交到 Git：

```bash
DOUBAO_COOKIE='你的豆包 Cookie' \
PYTHONPATH=. python -m doubao_watermark_free.cli parse-video \
  'https://www.doubao.com/video-sharing?share_id=...&video_id=...'
```

## 网络出口

豆包可能对不同网络出口返回不同页面。若只拿到客户端渲染外壳，接口会返回 `DOUBAO_THREAD_SSR_UNAVAILABLE`。你可以让 `doubao.com` 走能获得服务端渲染数据的网络出口，或把解析请求转发到自己的可信部署：

```bash
DOUBAO_PARSE_UPSTREAM_URL='https://你的服务/api/parse' \
PYTHONPATH=. uvicorn doubao_watermark_free.app:app --host 127.0.0.1 --port 8765
```

不要把含有 Cookie、Token 或内网信息的地址配置到公开服务。

## 测试

```bash
PYTHONPATH=. python tests/test_api_contract.py
PYTHONPATH=. python tests/test_performance_contract.py
PYTHONPATH=. python tests/test_desktop_ui_contract.py
PYTHONPATH=. python tests/test_tutorial_ui_contract.py
PYTHONPATH=. python -m compileall -q doubao_watermark_free
node --check doubao_watermark_free/static/app.js
```

## 致谢与许可

图片解析思路和部分实现源自 MIT 许可的 [`ihmily/doubao-nomark`](https://github.com/ihmily/doubao-nomark)。上游许可全文见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。本仓库暂未为其余原创代码授予额外开源许可证。
