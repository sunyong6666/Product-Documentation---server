"""磁盘路径仅由受控标识组成，上传的原始文件名只用于目录内查找。"""
import hashlib
import os
import re
import tempfile
from pathlib import Path

from ..core import config


def component(key):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", key):
        raise ValueError(f"Invalid storage ID: {key}")
    if len(key) > 64:
        # 长设备名缩短后再落盘，避免 Windows 路径过长。
        return "_" + hashlib.sha256(key.encode()).hexdigest()[:32]
    return "_" + key if Path(key).is_reserved() else key


def folder(device, parent):
    base = config.DATA / "devices" / component(device)
    return base / "folders" / component(parent) if parent else base / "root"


def article(device, parent, lang, node, revision):
    if lang not in ("zh", "en"):
        raise ValueError(lang)
    return folder(device, parent) / lang / component(node) / (component(revision) + ".md")


def image(device, parent, url):
    name = url.rsplit("/", 1)[-1]
    if not re.fullmatch(r"[a-z0-9_-]+\.(png|jpe?g|webp|gif|bmp)", name):
        raise ValueError(name)
    return folder(device, parent) / "img" / name


def save(path, raw):
    # 迁移重试时允许复用相同内容，遇到不同内容则停止，避免覆盖已有文件。
    if path.exists():
        if path.read_bytes() != raw:
            raise FileExistsError(f"File conflict: {path}")
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staging = Path(tmp.name)
        try:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            staging.unlink(missing_ok=True)
            raise
    try:
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)
    return True


def move_article(db, device, old, new, key):
    # 移动文章要复制全部历史版本，旧文件由连接在事务提交后清理。
    for row in db.execute("SELECT id,lang,source FROM revisions WHERE node=?", (key,)):
        before = article(device, old, row["lang"], key, row["id"])
        after = article(device, new, row["lang"], key, row["id"])
        db.write_file(after, row["source"].encode("utf-8"))
        db.remove_after_commit.append(before)


def cover(device, key):
    """设备封面不属于文章目录，独立保存，避免与共享配图互相影响。"""
    return config.DATA / "devices" / component(device) / "cover" / (component(key) + ".webp")
