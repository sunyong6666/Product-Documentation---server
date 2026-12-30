"""每个请求独享连接，数据库事务同时管理本次创建和待删除的文件。"""
import logging
import sqlite3

from ..core import config
from ..storage import deletion, files


class Connection(sqlite3.Connection):
    """提交后删除旧文件，回滚时仅删除本次新建的文件，保留复用文件。"""

    def __enter__(self):
        self.staged_device = None
        self.created = []
        self.remove_after_commit = []
        return super().__enter__()

    def write_file(self, path, raw):
        if files.save(path, raw):
            self.created.append(path)

    def __exit__(self, exc_type, exc, tb):
        committed = False
        try:
            result = super().__exit__(exc_type, exc, tb)
            committed = exc_type is None
            return result
        finally:
            if self.staged_device:
                deletion.finish(*self.staged_device, committed)
            for path in self.remove_after_commit if committed else self.created:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    logging.exception("Unable to remove unused file %s", path)


def connect():
    db = sqlite3.connect(config.DATA / "docs.sqlite3", timeout=10, check_same_thread=False, factory=Connection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db
