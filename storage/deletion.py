"""将设备目录暂时改名，提交后清理。进程意外中断时依据数据库状态恢复。"""
import logging
import re
import shutil

from ..core import config
from .files import component


def stage(device, instance):
    root = config.DATA.resolve() / "devices"
    source = root / component(device)
    if not re.fullmatch(r"[a-f0-9]{24}", instance):
        raise ValueError("Invalid device instance")
    if root.resolve() != root or source.resolve() != source or source.is_symlink():
        raise ValueError("Invalid device directory")
    if not source.exists():
        return None
    target = root / (".deleting-" + instance)
    if not source.is_dir() or target.exists() or target.is_symlink():
        raise ValueError("Unexpected device path")
    source.rename(target)
    return source, target


def finish(source, target, committed):
    if not committed:
        target.rename(source)
        return
    try:
        shutil.rmtree(target)
    except OSError:
        # 文件暂时被占用时保留隔离目录，下一次启动重试，不影响同名设备。
        logging.exception("设备目录清理失败，启动时重试 %s", target)


def recover(db):
    root = config.DATA.resolve() / "devices"
    if root.resolve() != root:
        return
    for target in root.glob(".deleting-*"):
        match = re.fullmatch(r"\.deleting-([a-f0-9]{24})", target.name)
        if not match or not target.is_dir() or target.is_symlink() or target.resolve() != target:
            continue
        row = db.execute("SELECT id FROM devices WHERE instance=?", (match[1],)).fetchone()
        if row:
            source = root / component(row["id"])
            if source.exists():
                raise FileExistsError(source)
            target.rename(source)
        else:
            finish(None, target, True)
