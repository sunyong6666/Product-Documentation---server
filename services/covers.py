"""设备封面只保留当前版本，原始默认图地址在首次替换时记录。"""
from io import BytesIO
from pathlib import PurePosixPath

from fastapi import HTTPException
from PIL import Image, ImageOps

from ..core.config import MAX_COVER
from ..core.ids import uid
from ..storage import files
from .records import one


def encode(file):
    if not file.size or file.size > MAX_COVER:
        raise HTTPException(400, "封面不能为空或超过 8 MB / Select a non-empty cover up to 8 MB")
    formats = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
    expected = formats.get(PurePosixPath(file.filename or "").suffix.lower())
    try:
        with Image.open(file.file, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.format != expected or image.width * image.height > 40_000_000 or getattr(image, "is_animated", False):
                raise ValueError()
            # 统一方向和尺寸，保留透明背景，去掉源文件中的拍摄信息。
            image.thumbnail((1440, 1440), Image.Resampling.LANCZOS)
            result = ImageOps.exif_transpose(image).convert("RGBA")
            output = BytesIO()
            result.save(output, "WEBP", quality=92)
            return output.getvalue()
    except (ValueError, OSError, SyntaxError, EOFError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, "请上传有效的 PNG、JPG 或 WebP 静态图片（≤ 4000 万像素） / Use a valid still PNG, JPG or WebP up to 40 MP") from exc


def update(db, device, file=None):
    current = one(db, "SELECT cover FROM devices WHERE id=?", device)["cover"]
    default = db.execute("SELECT original FROM device_cover_defaults WHERE device=?", (device,)).fetchone()
    if file is None:
        if not default:
            return {"cover": current}
        url = default["original"]
        db.execute("DELETE FROM device_cover_defaults WHERE device=?", (device,))
    else:
        key = uid()
        db.write_file(files.cover(device, key), encode(file))
        url = f"/api/covers/{device}/{key}.webp"
        if not default:
            db.execute("INSERT INTO device_cover_defaults VALUES(?,?)", (device, current))

    db.execute("UPDATE devices SET cover=? WHERE id=?", (url, device))
    # 新文件和数据库都提交成功后才删除旧图，不清理内置资源。
    if default:
        db.remove_after_commit.append(files.cover(device, PurePosixPath(current).stem))
    return {"cover": url}


def read(db, device, key, user):
    # 地址必须与设备当前封面一致，未公开设备仅允许已登录编辑预览。
    one(db, """SELECT id FROM devices WHERE id=? AND cover=? AND
        (? OR (visible=1 AND EXISTS (
            SELECT 1 FROM active_nodes n JOIN revisions r ON r.node=n.id
            WHERE n.device=devices.id AND r.lang='en' AND r.live=1)))""",
        device, f"/api/covers/{device}/{key}.webp", bool(user))
    try:
        return files.cover(device, key).read_bytes()
    except FileNotFoundError as exc:
        raise HTTPException(404) from exc
