"""访客查询仅返回可见设备及其已发布内容。"""
import json

from . import pictures


def directory(db, lang):
    # 首页按阅读树的深度优先顺序找到首篇文章，无需读取正文。
    rows = db.execute("""WITH RECURSIVE tree(id,device,ordering) AS (
        SELECT id,device,printf('%06d-%016d',position,sequence) FROM active_nodes WHERE parent IS NULL
        UNION ALL
        SELECT n.id,n.device,t.ordering||'/'||printf('%06d-%016d',n.position,n.sequence)
        FROM active_nodes n JOIN tree t ON n.parent=t.id)
        SELECT d.*,t.id AS article FROM devices d JOIN tree t ON d.id=t.device
        JOIN revisions r ON r.node=t.id AND r.live=1 AND r.lang='en'
        WHERE d.visible=1 ORDER BY d.position,d.rowid,t.ordering""")
    result = {}
    for row in rows:
        result.setdefault(row["id"], dict(id=row["id"], name=row[lang] or row["en"],
                          cover=row["cover"], path=f"#/docs/{row['id']}/{row['article']}"))
    return list(result.values())


def catalog(db, lang, device_id=None):
    products = []
    cache = {}
    for device in db.execute("SELECT * FROM devices WHERE visible=1 AND (? IS NULL OR id=?) ORDER BY position,rowid", (device_id, device_id)):
        groups, pages = {}, []
        rows = db.execute("""SELECT n.*, i.icon, e.body AS english, z.body AS chinese FROM active_nodes n
            LEFT JOIN node_icons i ON i.node=n.id AND n.parent IS NULL
            LEFT JOIN revisions e ON n.id=e.node AND e.live=1 AND e.lang='en'
            LEFT JOIN revisions z ON n.id=z.node AND z.live=1 AND z.lang='zh' AND ?='zh'
            WHERE device=? ORDER BY position,n.sequence""", (lang, device["id"]))
        for node in rows:
            groups.setdefault(node["parent"], []).append(node)

        def walk(parent=None, parents=()):
            tree = []
            for node in groups.get(parent, []):
                key = node["id"]
                item = dict(id=key)
                if node["icon"]:
                    item["icon"] = node["icon"]
                label = node[lang] or node["en"]
                if node["kind"] == "folder":
                    children = walk(key, (*parents, label))
                    if children:
                        tree.append(dict(**item, label=label, children=children))
                elif node["english"]:
                    # 以英文发布版本为基准，中文缺失时逐篇回退。
                    body = json.loads(node["chinese"] or node["english"])
                    pictures.resolve(db, body, device["id"], parent, cache)
                    pages.append(dict(**body, id=key, label=label, parents=parents,
                                      language="zh" if node["chinese"] else "en",
                                      path=f"#/docs/{device['id']}/{key}"))
                    tree.append(item)
            return tree

        tree = walk()
        if pages:
            products.append(dict(id=device["id"], name=device[lang] or device["en"],
                                 cover=device["cover"], edition=device["edition"], tree=tree, pages=pages))
    return products
