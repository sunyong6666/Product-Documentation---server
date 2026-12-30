"""管理工作区、文档节点和子目录。"""
from fastapi import APIRouter, Depends, Request

from ..schemas.content import DeleteNode, Node, NodeIcon, Ordering
from ..services import nodes
from .dependencies import connection, editor

router = APIRouter()


@router.get("/api/workspace")
def workspace(user=Depends(editor), db=Depends(connection, scope="function")):
    return nodes.workspace(db)


@router.post("/api/devices/{device}/nodes")
@router.put("/api/devices/{device}/nodes/{key}")
def save_node(device: str, data: Node, request: Request, key: str | None = None,
              user=Depends(editor), db=Depends(connection, scope="function")):
    return nodes.save_node(db, device, data, key, editing=request.method == "PUT")


@router.put("/api/devices/{device}/order")
def reorder(device: str, order: Ordering, user=Depends(editor), db=Depends(connection, scope="function")):
    return nodes.reorder(db, device, order)


@router.delete("/api/devices/{device}/nodes/{key}")
def delete_node(device: str, key: str, data: DeleteNode, user=Depends(editor),
                db=Depends(connection, scope="function")):
    return nodes.delete_node(db, device, key, data)


@router.put("/api/devices/{device}/nodes/{key}/icon")
def set_icon(device: str, key: str, data: NodeIcon, user=Depends(editor), db=Depends(connection, scope="function")):
    return nodes.set_icon(db, device, key, data.icon)
