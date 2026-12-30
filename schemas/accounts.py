"""登录、修改密码和管理员分配账号使用的请求体。"""
from pydantic import BaseModel, Field


class Credentials(BaseModel):
    name: str = Field(min_length=1, max_length=48)
    password: str = Field(min_length=1, max_length=128)


class Change(BaseModel):
    old: str = Field(max_length=128)
    password: str = Field(min_length=8, max_length=128)


class AccountUpdate(BaseModel):
    active: bool
    password: str | None = Field(default=None, min_length=8, max_length=128)
