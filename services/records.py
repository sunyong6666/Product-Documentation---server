"""将必要记录缺失统一映射为平台的双语错误。"""
from fastapi import HTTPException


def one(db, sql, *args):
    row = db.execute(sql, args).fetchone()
    if not row:
        raise HTTPException(404, "未找到记录 / Not found")
    return row


def folder(db, device, parent):
    one(db, "SELECT id FROM devices WHERE id=?", device)
    # 根目录的 parent 为 None，其他目录必须属于当前设备且可用。
    if parent is not None:
        one(db, "SELECT id FROM active_nodes WHERE device=? AND id=? AND kind='folder'", device, parent)
