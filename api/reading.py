"""公开的设备首页和多语言阅读目录。"""
from fastapi import APIRouter, Depends

from ..schemas.content import Language
from ..services import reading
from .dependencies import connection

router = APIRouter()


@router.get("/api/directory")
def directory(lang: Language = "zh", db=Depends(connection, scope="function")):
    return reading.directory(db, lang)


@router.get("/api/catalog")
def public(lang: Language = "zh", device: str | None = None, db=Depends(connection, scope="function")):
    return reading.catalog(db, lang, device)
