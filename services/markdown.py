"""校验 Markdown，复用离线导入器渲染正文，并保留本地图片文件名。"""
from html import escape
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from fastapi import HTTPException

from frontend.scripts.import_docs import render_article
from ..core import config
from ..core.config import MB
from . import pictures


def check(condition, detail):
    if not condition:
        raise HTTPException(400, detail)


def safe_name(name):
    parts = PurePosixPath(name.replace("\\", "/"))
    check(not parts.is_absolute() and ".." not in parts.parts and ":" not in name,
          "无效的相对路径 / Invalid relative path")
    return parts


def compile_upload(file, revision, route):
    try:
        check(PurePosixPath(file.filename or "").suffix.lower() == ".md", "仅支持 .md 文件 / Choose a .md file")
        check(file.size and file.size <= MB, "请上传非空 Markdown（≤ 1 MB） / Non-empty Markdown ≤ 1 MB")
        source = file.file.read().decode("utf-8-sig")
        check(source.strip() and "\x00" not in source, "请上传 UTF-8 Markdown / Use UTF-8 Markdown")

        def image(src, alt):
            # HTTPS 图片由读者浏览器加载，服务端无需下载。
            url = urlsplit(src)
            if url.scheme == "https" and url.hostname and url.username is None:
                return (f'<img src="{escape(src)}" alt="{escape(alt or env["title"])}" '
                        'referrerpolicy="no-referrer" loading="lazy" decoding="async" '
                        'tabindex="0" role="button" aria-haspopup="dialog">')
            check(not url.scheme and not url.netloc,
                  "图片请使用 HTTPS 地址或 img/文件名 / Use HTTPS or img/filename")
            key = safe_name(unquote(src))
            check(len(key.parts) == 2 and key.parts[0] == "img",
                  "请使用 img/文件名 引用图片 / Use img/filename")
            return pictures.placeholder(key.name, alt or key.stem)

        marker = config.DATA / revision / "article.md"
        env = dict(file=marker, upload_image=image, routes={marker: route})
        body = render_article(source, env)
        check(body["title"], "缺少标题 / Missing title")
        return source, body
    except UnicodeError as err:
        raise HTTPException(400, "请上传 UTF-8 Markdown / Use UTF-8 Markdown") from err
    except (ValueError, RuntimeError, OSError) as err:
        raise HTTPException(400, "请检查图片、链接及首行 # 标题 / Check images, links and # title") from err
