"""资料平台服务入口，保留 uvicorn service.main:app 的启动方式。"""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api import articles, auth, covers, devices, images, nodes, reading, users
from .api.site import mount_site
from .core.middleware import install
from .db.bootstrap import initialize


@asynccontextmanager
async def lifespan(app):
    initialize()
    yield


def create_app() -> FastAPI:
    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    install(app)
    for module in (auth, users, covers, reading, devices, nodes, images, articles):
        app.include_router(module.router)
    mount_site(app)
    return app


app = create_app()
