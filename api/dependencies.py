"""公共请求依赖。匿名访问只读取会话，编辑与账号管理分别校验权限。"""
from contextlib import closing

from fastapi import Depends, HTTPException, Request

from ..db.connection import connect
from ..services import accounts


def connection(request: Request):
    # 所有接口和权限依赖复用同一个连接。函数结束时提交或回滚，再发送响应。
    with closing(connect()) as db, db:
        db.execute("BEGIN" if request.method == "GET" else "BEGIN IMMEDIATE")
        yield db


def session(request: Request, db=Depends(connection, scope="function")):
    return accounts.session(db, request.cookies.get("docs_session", ""))


def editor(user=Depends(session)):
    if not user:
        raise HTTPException(401, "请登录 / Sign in")
    return user


def administrator(user=Depends(editor)):
    if not user["admin"]:
        raise HTTPException(403, "仅限管理员 / Administrator only")
    return user
