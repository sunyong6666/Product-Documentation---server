"""图片按设备、目录和文件名查找，文档不绑定具体文件版本。"""
import hashlib
import json
import re
from functools import lru_cache
from io import BytesIO
from html import escape, unescape
from pathlib import PurePosixPath

from fastapi import HTTPException
from PIL import Image

from ..core.config import MAX_FILE
from ..core.ids import uid
from ..storage import files
from .records import folder, one

FORMATS = {"PNG": "png", "JPEG": "jpg", "GIF": "gif", "WEBP": "webp", "BMP": "bmp"}


def lookup(db, device, parent, name):
    return db.execute("""SELECT * FROM pictures WHERE device=? AND parent IS ?
                         AND name=? COLLATE NOCASE AND listed=1""", (device, parent, name)).fetchone()


def disk(pic):
    return files.image(pic["device"], pic["parent"], pic["url"])


def inspect_image(name, raw):
    if not name or len(name) > 180 or re.search(r'[/\\:\x00-\x1f]', name) or name != name.strip():
        raise HTTPException(400, "文件名无效 / Invalid filename")
    try:
        with Image.open(BytesIO(raw)) as im:
            ext = FORMATS.get(im.format)
            suffix = PurePosixPath(name).suffix.lower().replace(".jpeg", ".jpg")
            if not ext or suffix != "." + ext or im.width * im.height > 40000000:
                raise ValueError()
            width, height = im.size
            im.verify()
    except (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, f"{name} 图片格式或尺寸无效 / Invalid image") from exc
    return ext, width, height


def add(db, device, parent, name, raw, info=None):
    ext, width, height = info or inspect_image(name, raw)
    key = uid()
    url = f"/api/img/{key}.{ext}"
    db.write_file(files.image(device, parent, url), raw)
    db.execute("INSERT INTO pictures VALUES(?,?,?,?,?,?,?,?,1)",
               (key, device, parent, name, url, width, height, len(raw)))
    return lookup(db, device, parent, name)


# 与 SQLite NOCASE 保持一致，只折叠 ASCII 大小写。
_CASE = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_LOCAL = re.compile(r'<img data-file="([^"]+)"([^>]*)>')


def placeholder(name, alt):
    return (f'<img data-file="{escape(name)}" alt="{escape(alt)}" '
            'loading="lazy" tabindex="0" role="button">')


def resolve(db, body, device, parent, cache):
    """阅读与预览共用同一套文件查找逻辑，缓存仅在一次请求中有效。"""
    def render(match):
        name = unescape(match[1])
        key = (device, parent, name.translate(_CASE))
        if key not in cache:
            pic = lookup(db, device, parent, name)
            cache[key] = pic if pic and disk(pic).is_file() else None
        pic = cache[key]
        if not pic:
            return f'<span class="missing" lang="zh-CN">原文缺少图片 · {escape(name)}</span>'
        url = pic["url"]
        version = PurePosixPath(url).stem
        if version != pic["id"]:
            url += "?v=" + version
        return f'<img src="{url}" width="{pic["width"]}" height="{pic["height"]}"{match[2]}>'

    body["html"] = _LOCAL.sub(render, body["html"])
    return body


def public_reference(db, pic):
    # 仅用来控制访客访问，未发布资料的配图不能通过直接链接泄露。
    marker = '<img data-file="' + escape(pic["name"]) + '"'
    return db.execute("""SELECT 1 FROM active_nodes n JOIN devices d ON d.id=n.device
        JOIN revisions r ON r.node=n.id WHERE n.device=? AND n.parent IS ? AND d.visible=1
        AND r.live=1 AND instr(lower(json_extract(r.body,'$.html')),lower(?))>0 LIMIT 1""",
        (pic["device"], pic["parent"], marker)).fetchone()


@lru_cache(maxsize=256)
def thumbnail(path):
    with Image.open(path) as im:
        im.thumbnail((384, 256))
        buf = BytesIO()
        im.save(buf, "WEBP", quality=80, method=2)
        return buf.getvalue()


def images(db, device, parent):
    folder(db, device, parent)
    rows = db.execute("""SELECT * FROM pictures WHERE device=? AND parent IS ? AND listed=1
                         ORDER BY rowid DESC""", (device, parent))
    return [dict(row) for row in rows]


def replace_image(db, pic, raw, info):
    # 保留图片逻辑 ID。新文件独立落盘，旧文件只在事务提交后清理。
    ext, width, height = info
    version = uid()
    url = f"/api/img/{version}.{ext}"
    db.write_file(files.image(pic["device"], pic["parent"], url), raw)
    db.execute("UPDATE pictures SET url=?,width=?,height=?,size=? WHERE id=?",
               (url, width, height, len(raw), pic["id"]))
    db.remove_after_commit.append(disk(pic))


def add_images(db, device, parent, uploads, confirmation=None):
    folder(db, device, parent)
    if len(uploads) > 100 or sum(f.size for f in uploads) > MAX_FILE:
        raise HTTPException(400, "每批最多 100 张、64 MB / Up to 100 files and 64 MB")
    # 整批校验后才写入。确认值绑定目录、文件内容、当前图片版本。
    changes, conflicts, seen = [], [], set()
    snapshot = hashlib.sha256(json.dumps([device, parent]).encode())
    for file in uploads:
        name, raw = file.filename, file.file.read()
        info = inspect_image(name, raw)
        if name.lower() in seen:
            raise HTTPException(400, "同一批次包含重名图片 / Duplicate filenames in batch")
        seen.add(name.lower())
        existing = lookup(db, device, parent, name)
        if existing and disk(existing).is_file() and disk(existing).read_bytes() == raw:
            continue
        changes.append((name, raw, info, existing))
        snapshot.update(json.dumps([name, hashlib.sha256(raw).hexdigest()]).encode())
        if existing:
            conflicts.append(dict(name=existing["name"]))
            snapshot.update(existing["url"].encode())
    if conflicts and confirmation != snapshot.hexdigest():
        raise HTTPException(409, dict(action="replace", conflicts=conflicts, confirmation=snapshot.hexdigest()))
    if confirmation and not conflicts:
        raise HTTPException(409, "图片已变更，请刷新后重试 / Images changed. Refresh and retry.")
    for name, raw, info, existing in changes:
        if existing:
            replace_image(db, existing, raw, info)
        else:
            add(db, device, parent, name, raw, info)
    return {"added": len(changes)-len(conflicts), "replaced": len(conflicts)}


def remove_image(db, device, parent, key, version):
    folder(db, device, parent)
    pic = one(db, "SELECT * FROM pictures WHERE device=? AND parent IS ? AND id=? AND listed=1",
              device, parent, key)
    if version and version != pic["url"]:
        raise HTTPException(409, "图片已变更，请刷新后重试 / Image changed. Refresh and retry.")
    db.execute("DELETE FROM pictures WHERE id=?", (key,))
    db.remove_after_commit.append(disk(pic))


def thumbnail_by_id(db, key):
    row = one(db, "SELECT * FROM pictures WHERE id=? AND listed=1", key)
    return thumbnail(disk(row))


def image_file(db, filename, user):
    url = "/api/img/" + filename
    pic = one(db, "SELECT * FROM pictures WHERE url=?", url)
    # 访客只能访问可见设备中已发布文章引用的图片。
    if not user and not public_reference(db, pic):
        raise HTTPException(404)
    if not disk(pic).is_file():
        raise HTTPException(404)
    return disk(pic)
