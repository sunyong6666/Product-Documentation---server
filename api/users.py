"""仅管理员可以分配、停用或重置编辑账号。"""
from fastapi import APIRouter, Depends

from ..schemas.accounts import AccountUpdate, Credentials
from ..services import accounts
from .dependencies import administrator, connection

router = APIRouter()


@router.get("/api/users")
def users(user=Depends(administrator), db=Depends(connection, scope="function")):
    return accounts.users(db)


@router.post("/api/users")
def allocate(data: Credentials, user=Depends(administrator), db=Depends(connection, scope="function")):
    return accounts.allocate(db, data)


@router.put("/api/users/{name}")
def update_user(name: str, data: AccountUpdate, user=Depends(administrator), db=Depends(connection, scope="function")):
    return accounts.update_user(db, name, data)
