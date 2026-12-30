"""设备和目录共用中英文名称，排序请求携带调整前后的完整列表。"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Language = Literal["zh", "en"]


class Names(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    en: str = Field(min_length=1, max_length=150)
    zh: str = Field(default="", max_length=150)


class Node(Names):
    kind: Literal["article", "folder"]
    parent: str | None = None
    position: int = Field(ge=0, le=999999)


class DeviceOrder(BaseModel):
    before: list[str]
    after: list[str]


class Ordering(DeviceOrder):
    parent: str | None = None

class DeleteDevice(BaseModel):
    instance: str = Field(pattern=r"^[a-f0-9]{24}$")
    confirm: bool = Field(strict=True)

class NodeIcon(BaseModel):
    # null 代表恢复默认图标，仅允许选择前端内置的标识。
    icon: str | None = Field(max_length=64)


class DeleteNode(BaseModel):
    confirm: bool = Field(strict=True)
    parent: str | None
