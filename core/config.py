"""统一解析路径，保证从不同工作目录启动时仍能找到原有数据。"""
import os
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
FRONT = SERVICE.parent / "frontend"
DATA = Path(os.getenv("DOCS_DATA", SERVICE / "data")).resolve()

TTL = 8 * 3600
MB = 1024 ** 2
MAX_FILE = 64 * MB
MAX_COVER = 8 * MB
