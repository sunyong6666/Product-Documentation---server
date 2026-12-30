"""目录、文章、版本和图片使用稳定的随机标识，改名不改变磁盘路径。"""
import secrets


def uid():
    return secrets.token_hex(12)
