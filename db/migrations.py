"""先索引旧文档的配图，再迁移文件并更新正文中的地址。迁移标记随事务提交。"""
import json
import re
from urllib.parse import unquote
from html import escape, unescape

from PIL import Image

from ..core import config
from ..core.ids import uid
from ..services.pictures import add, lookup, placeholder
from ..storage.files import article, component, image


def upgrade(db):
    # 旧库若还有隐藏内容，保留原视图以免升级后意外公开。空表可安全停用。
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='archived'").fetchone():
        if not db.execute("SELECT 1 FROM archived LIMIT 1").fetchone():
            db.execute("DROP VIEW IF EXISTS active_nodes")
            db.execute("DROP TABLE archived")
            db.execute("CREATE VIEW active_nodes AS SELECT rowid AS sequence,* FROM nodes")
    # 老库没有设备排序字段，沿用插入顺序作为首次排序。
    if not any(row["name"] == "position" for row in db.execute("PRAGMA table_info(devices)")):
        db.execute("ALTER TABLE devices ADD COLUMN position INTEGER NOT NULL DEFAULT 0")
        db.execute("UPDATE devices SET position=rowid")
    # 设备英文名可复用，用独立标识防止旧页面误删重建的同名设备。
    if not any(row["name"] == "instance" for row in db.execute("PRAGMA table_info(devices)")):
        db.execute("ALTER TABLE devices ADD COLUMN instance TEXT")
        db.execute("UPDATE devices SET instance=lower(hex(randomblob(12)))")


def index_images(db):
    if db.execute("SELECT 1 FROM migrations WHERE name='image-filenames'").fetchone():
        return
    # 仅在首次导入或升级时使用旧图片映射。
    db.execute("CREATE TABLE IF NOT EXISTS picture_refs(picture TEXT, revision TEXT, PRIMARY KEY(picture,revision))")
    if not db.execute("SELECT 1 FROM migrations WHERE name='pictures'").fetchone():
        index_existing(db)
        db.execute("INSERT INTO migrations VALUES('pictures')")
    migrate(db)
    migrate_image_names(db)
    db.execute("DROP TABLE picture_refs")
    db.execute("INSERT INTO migrations VALUES('image-filenames')")


def migrate_image_names(db):
    """仅转换本地图片标签，保留原文、外部链接、版本和发布状态。"""
    names = {row["url"]: row["name"] for row in db.execute("SELECT url,name FROM pictures")}
    old = re.compile(r'<img src="(/api/img/[^"?]+)(?:\?[^"]*)?"(?: width="\d+" height="\d+")?([^>]*)>')
    missing = re.compile(r'<span class="missing" lang="zh-CN">原文缺少图片 · ([^<]+)</span>')

    def convert(match):
        return f'<img data-file="{escape(names[match[1]])}"{match[2]}>'

    for row in db.execute("SELECT id,body FROM revisions").fetchall():
        body = json.loads(row["body"])
        html = old.sub(convert, body["html"])
        html = missing.sub(lambda m: placeholder(unescape(m[1]), unescape(m[1])), html)
        if html != body["html"]:
            body["html"] = html
            db.execute("UPDATE revisions SET body=? WHERE id=?",
                       (json.dumps(body, ensure_ascii=False), row["id"]))


def legacy_disk(url):
    if url.startswith("./manuals/"):
        return config.FRONT / "dist" / unquote(url[2:])
    if url.startswith("/api/media/"):
        return config.DATA / url.removeprefix("/api/media/")
    return config.DATA / "img" / url.split("/")[-1]


def index_existing(db):
    rows = db.execute("""SELECT r.id,n.device,n.parent,r.body FROM revisions r JOIN nodes n ON n.id=r.node
                         ORDER BY r.live DESC,r.rowid DESC""")
    folders = {}
    for row in rows:
        html = json.loads(row["body"])["html"]
        for url in re.findall(r'<img src="((?:\./manuals/|/api/media/)[^"]+)"', html):
            path = legacy_disk(url)
            if not path.is_file():
                continue
            if url.startswith("./manuals/"):
                relative = path.relative_to(config.FRONT / "dist" / "manuals" / row["device"])
                folders[(row["device"], relative.parent)] = row["parent"]
            match = lookup(db, row["device"], row["parent"], path.name)
            if match and match["url"] == url:
                key = match["id"]
            else:
                key = uid()
                with Image.open(path) as im:
                    db.execute("INSERT INTO pictures VALUES(?,?,?,?,?,?,?,?,?)",
                               (key, row["device"], row["parent"], path.name, url, im.width, im.height,
                                path.stat().st_size, int(not match)))
            db.execute("INSERT OR IGNORE INTO picture_refs VALUES(?,?)", (key, row["id"]))

    # 静态构建仅复制被引用的配图，这里补齐原目录中未被引用的图片。
    catalog = json.loads((config.FRONT / "catalog.json").read_text("utf-8"))
    roots = {p["id"]: (config.FRONT / p["entry"]).resolve().parent for p in catalog}
    for (device, relative), parent in folders.items():
        if device not in roots:
            continue
        for path in (roots[device] / relative).glob("*"):
            if (path.is_file() and path.suffix.lower() in {".png",".gif",".jpg",".jpeg",".webp",".bmp"}
                    and not lookup(db, device, parent, path.name)):
                add(db, device, parent, path.name, path.read_bytes())


def migrate(db):
    if db.execute("SELECT 1 FROM migrations WHERE name='device-files'").fetchone():
        return
    replacements = {}
    for pic in db.execute("SELECT * FROM pictures").fetchall():
        old = pic["url"]
        path = legacy_disk(old)
        url = "/api/img/" + component(pic["id"]) + path.suffix.lower()
        target = image(pic["device"], pic["parent"], url)
        # 初次索引时补录的配图已经在目标目录。
        if not path.exists() and old == url:
            path = target
        raw = path.read_bytes()
        if len(raw) != pic["size"]:
            raise ValueError(f"Image size mismatch: {path}")
        db.write_file(target, raw)
        if old != url:
            db.execute("UPDATE pictures SET url=? WHERE id=?", (url, pic["id"]))
            for ref in db.execute("SELECT revision FROM picture_refs WHERE picture=?", (pic["id"],)):
                replacements.setdefault(ref["revision"], {})[old] = url

    sources = None
    for row in db.execute("""SELECT r.*,n.device,n.parent FROM revisions r
                             JOIN nodes n ON n.id=r.node""").fetchall():
        source = row["source"]
        if source is None:
            if sources is None:
                sources = json.loads((config.FRONT / "src/generated/sources.json").read_text("utf-8"))
            source = sources[row["device"]][row["node"]]
        path = article(row["device"], row["parent"], row["lang"], row["node"], row["id"])
        db.write_file(path, source.encode("utf-8"))
        body = json.loads(row["body"])
        for old, new in replacements.get(row["id"], {}).items():
            body["html"] = body["html"].replace(f'src="{old}"', f'src="{new}"')
        if re.search(r'<img src="(?:\./manuals/|/api/media/)', body["html"]):
            raise ValueError(f"Unresolved image in revision {row['id']}")
        db.execute("UPDATE revisions SET source=?,body=? WHERE id=?",
                   (source, json.dumps(body, ensure_ascii=False), row["id"]))
    db.execute("INSERT INTO migrations VALUES('device-files')")
