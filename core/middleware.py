"""统一处理来源校验、上传限制、响应头及数据库约束冲突。"""
import os
import sqlite3

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import MAX_COVER, MAX_FILE, MB


async def protect(request: Request, call_next):
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if request.headers.get("x-docs") != "1" or (origin and origin != str(request.base_url).rstrip("/")):
            return JSONResponse({"detail": "Invalid origin"}, 403)
        # 请求体额外预留 64 KiB 给 multipart 边界和表单头，文件大小在业务层再次校验。
        limit = MB if request.url.path.startswith("/api/articles/") else MAX_FILE
        if request.url.path.startswith("/api/devices/") and request.url.path.rstrip("/").endswith("/cover"):
            limit = MAX_COVER
        if not request.headers.get("content-length", "").isdigit() or int(request.headers["content-length"]) > limit + 65536:
            return JSONResponse({"detail": f"上传限制 / Upload limit: {limit // MB} MB"}, 413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


async def conflict(request, exc):
    return JSONResponse({"detail": "名称已使用 / Already exists"}, 409)


def install(app: FastAPI):
    hosts = os.getenv("DOCS_HOSTS", "127.0.0.1,localhost").split(",")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    app.middleware("http")(protect)
    app.add_exception_handler(sqlite3.IntegrityError, conflict)
