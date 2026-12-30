"""会话和个人密码，密码变更后退出该账号的所有会话。"""
import os

from fastapi import APIRouter, Depends, Request, Response

from ..core.config import TTL
from ..schemas.accounts import Change, Credentials
from ..services import accounts
from .dependencies import connection, editor, session

router = APIRouter()


@router.get("/api/session")
def identity(user=Depends(session)):
    return user


@router.post("/api/login")
def login(data: Credentials, request: Request, response: Response, db=Depends(connection, scope="function")):
    token, identity = accounts.login(db, data, request.cookies.get("docs_session", ""))
    response.set_cookie("docs_session", token, max_age=TTL, httponly=True, samesite="strict",
                        secure=os.getenv("DOCS_HTTPS") == "1")
    return identity


@router.post("/api/logout")
def logout(request: Request, response: Response, db=Depends(connection, scope="function")):
    accounts.logout(db, request.cookies.get("docs_session", ""))
    response.delete_cookie("docs_session")


@router.post("/api/password")
def change(data: Change, response: Response, user=Depends(editor), db=Depends(connection, scope="function")):
    accounts.change(db, user["name"], data)
    response.delete_cookie("docs_session")
