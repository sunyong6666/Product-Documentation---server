"""会话只保存令牌摘要，口令继续使用原有盐值和 scrypt 参数。"""
import hashlib
import secrets

from fastapi import HTTPException


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    key = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=32768, r=8, p=1,
                         maxmem=64 * 1024**2)
    return salt + ":" + key.hex()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def verify(password, stored):
    if not secrets.compare_digest(password_hash(password, stored.split(":")[0]), stored):
        raise HTTPException(401, "账号或密码不正确 / Invalid credentials")
