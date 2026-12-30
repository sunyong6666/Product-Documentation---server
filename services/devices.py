"""设备标识在创建后保持稳定，公开状态与首页顺序独立维护。"""
import re

from fastapi import HTTPException

from ..core.ids import uid
from ..storage import deletion
from .records import one


def create_device(db, data):
    key = re.sub("[^a-z0-9]+", "-", data.en.lower()).strip("-") or uid()
    db.execute("""INSERT INTO devices(id,en,zh,instance,position)
                  SELECT ?,?,?,?,coalesce(max(position),0)+1 FROM devices""", (key, data.en, data.zh, uid()))
    return {"id": key}


def rename_device(db, device, data):
    one(db, "SELECT id FROM devices WHERE id=?", device)
    db.execute("UPDATE devices SET en=?,zh=? WHERE id=?", (data.en, data.zh, device))


def visibility(db, device, visible):
    one(db, "SELECT id FROM devices WHERE id=?", device)
    if visible and not db.execute("""SELECT 1 FROM active_nodes JOIN revisions ON active_nodes.id=node
                       WHERE device=? AND live=1 AND lang='en'""", (device,)).fetchone():
        raise HTTPException(400, "请先发布英文文章 / Publish an English article first")
    db.execute("UPDATE devices SET visible=? WHERE id=?", (visible, device))


def order_devices(db, order):
    # 校验旧顺序和新列表的成员，避免并发操作覆盖其他编辑的调整。
    keys = [row[0] for row in db.execute("SELECT id FROM devices ORDER BY position,rowid")]
    if keys != order.before or sorted(keys) != sorted(order.after):
        raise HTTPException(409, "设备列表已变更，请刷新后重试 / Devices changed. Refresh and try again.")
    db.executemany("UPDATE devices SET position=? WHERE id=?", enumerate(order.after, 1))

def delete_device(db, device, data):
    # 在写事务中重新核对状态，防止弹窗打开期间设备被重新公开或重建。
    row = one(db, "SELECT visible,instance FROM devices WHERE id=?", device)
    if not data.confirm:
        raise HTTPException(400, "请先确认删除 / Confirm deletion first")
    if row["visible"]:
        raise HTTPException(409, "请先下架设备 / Hide the device first")
    if row["instance"] != data.instance:
        raise HTTPException(409, "设备已变更，请刷新后重试 / Device changed. Refresh and try again.")

    # 使用完整的 nodes 表，兼容旧库的隐藏子树。先清关联记录，再清主记录。
    db.execute("DELETE FROM pictures WHERE device=?", (device,))
    db.execute("DELETE FROM revisions WHERE node IN (SELECT id FROM nodes WHERE device=?)", (device,))
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='archived'").fetchone():
        db.execute("DELETE FROM archived WHERE node IN (SELECT id FROM nodes WHERE device=?)", (device,))
    db.execute("DELETE FROM nodes WHERE device=?", (device,))
    db.execute("DELETE FROM device_cover_defaults WHERE device=?", (device,))
    db.execute("DELETE FROM devices WHERE id=?", (device,))
    try:
        db.staged_device = deletion.stage(device, row["instance"])
    except (OSError, ValueError) as exc:
        raise HTTPException(409, "设备文件暂时无法移除，请稍后重试 / Cannot remove device files. Try again later.") from exc
