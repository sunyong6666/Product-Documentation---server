"""文章上传、版本列表、预览与发布。"""
from fastapi import APIRouter, Depends, UploadFile

from ..schemas.content import Language
from ..services import articles
from .dependencies import connection, editor

router = APIRouter()


@router.get("/api/articles/{key}")
def versions(key: str, user=Depends(editor), db=Depends(connection, scope="function")):
    return articles.versions(db, key)


@router.post("/api/articles/{key}")
def upload(key: str, lang: Language, file: UploadFile, user=Depends(editor), db=Depends(connection, scope="function")):
    return articles.upload(db, key, lang, file, user["name"])


@router.get("/api/revisions/{revision}")
def preview(revision: str, user=Depends(editor), db=Depends(connection, scope="function")):
    return articles.preview(db, revision)


@router.post("/api/revisions/{revision}/publish")
def publish(revision: str, user=Depends(editor), db=Depends(connection, scope="function")):
    return articles.publish(db, revision)
