"""维护设备目录树、同级排序和永久删除。"""
import json

from fastapi import HTTPException

from ..core.config import FRONT
from ..core.ids import uid
from ..storage import files
from .records import folder, one


def workspace(db):
    return dict(devices=[dict(d) for d in db.execute("SELECT * FROM devices ORDER BY position,rowid")],
                nodes=[dict(n) for n in db.execute("""SELECT n.*, i.icon,
                       EXISTS(SELECT 1 FROM revisions WHERE node=n.id AND lang='en' AND live=1) AS has_en,
                       EXISTS(SELECT 1 FROM revisions WHERE node=n.id AND lang='zh' AND live=1) AS has_zh
                       FROM active_nodes n LEFT JOIN node_icons i ON i.node=n.id AND n.parent IS NULL ORDER BY position,sequence""")])


def save_node(db, device, data, key, editing):
    one(db, "SELECT id FROM devices WHERE id=?", device)
    if editing:
        old = one(db, "SELECT parent FROM active_nodes WHERE id=? AND device=? AND kind=?", key, device, data.kind)
    else:
        key = uid()
    parent = data.parent
    # 沿目标父链逐级检查，阻止跨设备移动和把目录移入自身后代。
    while parent is not None:
        if parent == key:
            raise HTTPException(400, "不能移到自身或子目录 / Circular hierarchy")
        parent = one(db, "SELECT parent FROM active_nodes WHERE id=? AND device=? AND kind='folder'",
                     parent, device)["parent"]
    if editing:
        if data.kind == "article" and old["parent"] != data.parent:
            files.move_article(db, device, old["parent"], data.parent, key)
        db.execute("UPDATE nodes SET parent=?,en=?,zh=?,position=? WHERE id=?",
                   (data.parent, data.en, data.zh, data.position, key))
    else:
        db.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?)",
                   (key, device, data.parent, data.kind, data.en, data.zh, data.position))
    return {"id": key}


def reorder(db, device, order):
    folder(db, device, order.parent)
    keys = [n[0] for n in db.execute("""SELECT id FROM active_nodes WHERE device=? AND parent IS ?
                                      ORDER BY position,sequence""", (device, order.parent))]
    if keys != order.before or sorted(keys) != sorted(order.after):
        raise HTTPException(409, "目录已变更，请刷新 / Folder changed. Refresh first.")
    db.executemany("UPDATE nodes SET position=? WHERE id=?",
                   [(i * 10, key) for i, key in enumerate(order.after, 1)])


def delete_node(db, device, key, data):
    target = one(db, "SELECT parent FROM active_nodes WHERE device=? AND id=?", device, key)
    if not data.confirm:
        raise HTTPException(400, "请先确认删除 / Confirm deletion first")
    if target["parent"] != data.parent:
        raise HTTPException(409, "项目已移动，请刷新后重试 / Item moved. Refresh and try again.")

    # 在当前写事务内固定整棵子树，避免拼接长 ID 列表。临时表随请求连接关闭。
    db.execute("""CREATE TEMP TABLE removing AS WITH RECURSIVE branch(id) AS (
        SELECT ? UNION ALL SELECT n.id FROM active_nodes n JOIN branch b ON n.parent=b.id
        WHERE n.device=?) SELECT id FROM branch""", (key, device))
    if db.execute("""SELECT 1 FROM nodes WHERE parent IN removing AND id NOT IN removing""").fetchone():
        raise HTTPException(409, "目录包含旧版隐藏内容，无法删除 / Folder contains legacy hidden items")

    for r in db.execute("""SELECT r.id,r.lang,r.node,n.parent FROM revisions r
                           JOIN nodes n ON n.id=r.node WHERE n.id IN removing"""):
        db.remove_after_commit.append(files.article(device, r["parent"], r["lang"], r["node"], r["id"]))
    db.execute("DELETE FROM revisions WHERE node IN removing")
    # 文章只按当前目录查图，删除目录时连同其 img 文件一并清理。
    for pic in db.execute("SELECT parent,url FROM pictures WHERE device=? AND parent IN removing", (device,)):
        db.remove_after_commit.append(files.image(device, pic["parent"], pic["url"]))
    db.execute("DELETE FROM pictures WHERE device=? AND parent IN removing", (device,))
    db.execute("DELETE FROM nodes WHERE id IN removing")


# 与前端共用图标清单，不接收任意 SVG、HTML 或外部资源地址。
ICON_NAMES = frozenset(
    name for group in json.loads((FRONT / "src/chapterIcons.json").read_text("utf-8-sig"))
    for name in group["icons"]
)


def set_icon(db, device, key, icon):
    row = one(db, "SELECT parent FROM active_nodes WHERE device=? AND id=?", device, key)
    if row["parent"] is not None:
        raise HTTPException(400, "仅根目录下的项目可设置图标 / Only top-level items can have icons")
    if icon is None:
        db.execute("DELETE FROM node_icons WHERE node=?", (key,))
    elif icon in ICON_NAMES:
        db.execute("""INSERT INTO node_icons(node,icon) VALUES(?,?)
                      ON CONFLICT(node) DO UPDATE SET icon=excluded.icon""", (key, icon))
    else:
        raise HTTPException(400, "请选择内置图标 / Select a built-in icon")
    return {"icon": icon}
