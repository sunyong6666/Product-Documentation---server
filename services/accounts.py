"""账号和会话共用数据库事务，停用账号或修改密码时注销相关会话。"""
import re
import secrets
import time

from fastapi import HTTPException

from ..core.config import TTL
from ..core.security import digest, password_hash, verify
from .records import one


def users(db):
    return [dict(r) for r in db.execute("SELECT name,active FROM users ORDER BY rowid")]


def allocate(db, data):
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{2,48}", data.name) or len(data.password) < 8:
        raise HTTPException(400, "账号 2–48 位，密码至少 8 位 / Check username and password length")
    db.execute("INSERT INTO users(name,password) VALUES(?,?)", (data.name, password_hash(data.password)))


def update_user(db, name, data):
    account = one(db, "SELECT * FROM users WHERE name=?", name)
    if account["name"] == "admin":
        raise HTTPException(403, "管理员不能停用或重置 / Protected administrator")
    password = password_hash(data.password) if data.password else account["password"]
    db.execute("UPDATE users SET password=?,active=? WHERE name=?", (password, data.active, name))
    db.execute("DELETE FROM sessions WHERE name=?", (account["name"],))


def session(db, token):
    row = db.execute("""SELECT u.name FROM sessions s JOIN users u ON s.name=u.name
                        WHERE s.id=? AND s.expires>? AND u.active=1""",
                     (digest(token), time.time())).fetchone()
    return dict(name=row["name"], admin=row["name"] == "admin") if row else None


def login(db, data, previous_token):
    row = db.execute("SELECT * FROM users WHERE name=? AND active=1", (data.name,)).fetchone()
    if not row:
        raise HTTPException(401, "账号或密码不正确 / Invalid credentials")
    verify(data.password, row["password"])
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM sessions WHERE expires<=? OR id=?",
               (time.time(), digest(previous_token)))
    db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), row["name"], time.time() + TTL))
    return token, dict(name=row["name"], admin=row["name"] == "admin")


def logout(db, token):
    db.execute("DELETE FROM sessions WHERE id=?", (digest(token),))


def change(db, name, data):
    verify(data.old, one(db, "SELECT password FROM users WHERE name=?", name)["password"])
    db.execute("UPDATE users SET password=? WHERE name=?", (password_hash(data.password), name))
    db.execute("DELETE FROM sessions WHERE name=?", (name,))
