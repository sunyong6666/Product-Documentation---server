"""目录图片管理、缩略图和公开图片访问。"""
from fastapi import APIRouter, Depends, Form, Response, UploadFile
from fastapi.responses import FileResponse

from ..services import pictures
from .dependencies import connection, editor, session

router = APIRouter()


@router.get("/api/devices/{device}/images")
def images(device: str, parent: str | None = None, user=Depends(editor), db=Depends(connection, scope="function")):
    return pictures.images(db, device, parent)


@router.post("/api/devices/{device}/images")
def add_images(device: str, files: list[UploadFile], confirmation: str | None = Form(None),
               parent: str | None = None,
               user=Depends(editor), db=Depends(connection, scope="function")):
    return pictures.add_images(db, device, parent, files, confirmation)


@router.delete("/api/devices/{device}/images/{key}")
def remove_image(device: str, key: str, parent: str | None = None, version: str | None = None,
                user=Depends(editor), db=Depends(connection, scope="function")):
    return pictures.remove_image(db, device, parent, key, version)


@router.get("/api/thumbnails/{key}")
def thumbnail(key: str, user=Depends(editor), db=Depends(connection, scope="function")):
    return Response(pictures.thumbnail_by_id(db, key), media_type="image/webp")


@router.get("/api/img/{filename}")
def image_file(filename: str, user=Depends(session), db=Depends(connection, scope="function")):
    return FileResponse(pictures.image_file(db, filename, user))
