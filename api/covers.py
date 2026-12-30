"""设备首页封面。访客只可读取在架设备的当前封面。"""
from fastapi import APIRouter, Depends, Response, UploadFile

from ..services import covers
from .dependencies import connection, editor, session

router = APIRouter()


@router.put("/api/devices/{device}/cover")
def upload_cover(device: str, file: UploadFile, user=Depends(editor), db=Depends(connection, scope="function")):
    return covers.update(db, device, file)


@router.delete("/api/devices/{device}/cover")
def reset_cover(device: str, user=Depends(editor), db=Depends(connection, scope="function")):
    return covers.update(db, device)


@router.get("/api/covers/{device}/{key}.webp")
def device_cover(device: str, key: str, user=Depends(session), db=Depends(connection, scope="function")):
    return Response(covers.read(db, device, key, user), media_type="image/webp")
