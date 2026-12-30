"""仅开放前端入口和静态资源，离线手册和后台数据不挂载到公网。"""
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..core.config import FRONT


def site():
    return FileResponse(FRONT / "dist/index.html")


def mount_site(app: FastAPI):
    app.get("/index.html")(site)
    app.get("/")(site)
    for name in ("assets", "images"):
        app.mount("/" + name, StaticFiles(directory=FRONT / "dist" / name), name=name)
