"""初始化数据库。首次部署导入示例，后续启动只运行尚未完成的升级。"""
import json
import os
from contextlib import closing
from pathlib import Path

from ..core import config
from ..core.ids import uid
from ..core.security import password_hash
from ..storage import deletion
from .connection import connect
from .migrations import index_images, upgrade

SCHEMA = Path(__file__).with_name("schema.sql").read_text("utf-8")


def initialize():
    config.DATA.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
        # 先取得写锁，再判断是否初始化，避免多个进程重复导入。
        db.execute("BEGIN IMMEDIATE")
        upgrade(db)
        deletion.recover(db)
        if not db.execute("SELECT 1 FROM users WHERE name='admin'").fetchone():
            password = os.getenv("DOCS_ADMIN_PASSWORD", "admin666")
            db.execute("INSERT INTO users(name,password) VALUES('admin',?)", (password_hash(password),))
            products = json.loads((config.FRONT / "src/generated/catalog.json").read_text("utf-8"))
            for position, product in enumerate(products, 1):
                seed(db, product, position)
        index_images(db)


def seed(db, product, position):
    device = product["id"]
    db.execute("INSERT INTO devices(id,en,visible,cover,edition,position,instance) VALUES(?,?,1,?,?,?,?)",
               (device, product["name"], product["cover"], product["edition"], position, uid()))
    pages = {page["id"]: page for page in product["pages"]}

    def visit(items, parent=None):
        for i, item in enumerate(items, 1):
            folder = "children" in item
            key = uid() if folder else item["id"]
            page = item if folder else pages[key]
            db.execute("INSERT INTO nodes VALUES(?,?,?,?,?,?,?)",
                       (key, device, parent, "folder" if folder else "article",
                        page["en"] if folder else page["title"], page["label"], i * 10))
            if folder:
                visit(item["children"], key)
            else:
                body = {k: page[k] for k in ("title", "headings", "sections", "html")}
                db.execute("""INSERT INTO revisions(id,node,lang,author,filename,body,live)
                              VALUES(?,?,'en','admin','AI-Vision-docs',?,1)""",
                           (uid(), key, json.dumps(body, ensure_ascii=False)))
    visit(product["tree"])
