"""文章版本不可变，发布或回退只切换同语言版本的 live 标记。"""
import json

from fastapi import HTTPException

from ..core.ids import uid
from ..storage import files
from . import pictures
from .markdown import compile_upload
from .records import one


def versions(db, key):
    return [dict(r) for r in db.execute("""SELECT id,lang,filename,author,created,live FROM revisions
                                          WHERE node=? ORDER BY rowid DESC""", (key,))]


def upload(db, key, lang, file, author):
    # 原文和渲染模板在同一事务中保存，上传不改变线上版本。
    node = one(db, "SELECT device,parent FROM active_nodes WHERE id=? AND kind='article'", key)
    revision = uid()
    source, body = compile_upload(file, revision, f"#/docs/{node['device']}/{key}")
    path = files.article(node["device"], node["parent"], lang, key, revision)
    db.write_file(path, source.encode("utf-8"))
    db.execute("""INSERT INTO revisions(id,node,lang,author,filename,source,body)
                  VALUES(?,?,?,?,?,?,?)""", (revision, key, lang, author,
                  file.filename[:200], source, json.dumps(body, ensure_ascii=False)))
    return {"id": revision}


def preview(db, revision):
    row = one(db, """SELECT r.body,n.device,n.parent FROM revisions r
                     JOIN nodes n ON n.id=r.node WHERE r.id=?""", revision)
    return pictures.resolve(db, json.loads(row["body"]), row["device"], row["parent"], {})


def publish(db, revision):
    row = one(db, "SELECT node,lang FROM revisions WHERE id=?", revision)
    if row["lang"] == "zh" and not db.execute(
            "SELECT 1 FROM revisions WHERE node=? AND lang='en' AND live=1", (row["node"],)).fetchone():
        raise HTTPException(400, "请先发布该文章的英文版 / Publish English first")
    db.execute("UPDATE revisions SET live=0 WHERE node=? AND lang=? AND live=1", tuple(row))
    db.execute("UPDATE revisions SET live=1 WHERE id=?", (revision,))
