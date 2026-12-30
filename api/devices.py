"""设备创建、改名、显示状态及首页排序。"""
from fastapi import APIRouter, Depends

from ..schemas.content import DeleteDevice, DeviceOrder, Names
from ..services import devices
from .dependencies import connection, editor

router = APIRouter()


@router.post("/api/devices")
def create_device(data: Names, user=Depends(editor), db=Depends(connection, scope="function")):
    return devices.create_device(db, data)


@router.put("/api/devices/{device}")
def rename_device(device: str, data: Names, user=Depends(editor), db=Depends(connection, scope="function")):
    return devices.rename_device(db, device, data)


@router.put("/api/devices/{device}/visibility")
def visibility(device: str, visible: bool, user=Depends(editor), db=Depends(connection, scope="function")):
    return devices.visibility(db, device, visible)


@router.put("/api/directory/order")
def order_devices(order: DeviceOrder, user=Depends(editor), db=Depends(connection, scope="function")):
    return devices.order_devices(db, order)

@router.delete("/api/devices/{device}")
def delete_device(device: str, data: DeleteDevice, user=Depends(editor), db=Depends(connection, scope="function")):
    return devices.delete_device(db, device, data)
