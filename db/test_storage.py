"""独立验证数据库事务、文件清理和旧库升级，不需要加载示例文档。"""
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ..core import config
from ..db.connection import connect
from ..db.migrations import upgrade
from ..storage import files


class StorageTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(config, "DATA", root))
        self.db = self.enterContext(closing(connect()))
        self.old = files.article("demo", None, "en", "intro", "v1")
        self.new = files.article("demo", "chapter", "en", "intro", "v1")
        with self.db as db:
            db.execute("CREATE TABLE revisions(id, lang, source, node)")
            db.execute("INSERT INTO revisions VALUES('v1', 'en', '# Title', 'intro')")
            db.write_file(self.old, b"# Title")

    def test_rollback_move(self):
        # 模拟移动文章后，后续 SQL 或业务校验失败。
        with self.assertRaises(RuntimeError), self.db as db:
            files.move_article(db, "demo", None, "chapter", "intro")
            self.assertTrue(self.new.exists())
            self.assertTrue(self.old.exists())
            raise RuntimeError("中断事务")
        self.assertFalse(self.new.exists())
        self.assertEqual(self.old.read_bytes(), b"# Title")

    def test_retry_does_not_remove_existing_file(self):
        with self.assertRaises(FileExistsError), self.db as db:
            db.write_file(self.old, b"# Title")
            db.write_file(self.old, b"# Different")
        self.assertEqual(self.old.read_bytes(), b"# Title")

    def test_device_order_upgrade_runs_once(self):
        with self.db as db:
            db.execute("CREATE TABLE devices(id TEXT PRIMARY KEY)")
            db.executemany("INSERT INTO devices VALUES(?)", [("b",), ("a",)])
            upgrade(db)
            self.assertEqual([r[0] for r in db.execute("SELECT id FROM devices ORDER BY position")], ["b", "a"])
            db.execute("UPDATE devices SET position=10 WHERE id='b'")
            upgrade(db)
            self.assertEqual(db.execute("SELECT position FROM devices WHERE id='b'").fetchone()[0], 10)

    def test_retire_empty_archive_only(self):
        with self.db as db:
            db.execute("CREATE TABLE devices(id TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE nodes(id TEXT PRIMARY KEY)")
            db.execute("INSERT INTO nodes VALUES('hidden')")
            db.execute("CREATE TABLE archived(node TEXT PRIMARY KEY)")
            db.execute("INSERT INTO archived VALUES('hidden')")
            db.execute("CREATE VIEW active_nodes AS SELECT * FROM nodes WHERE id NOT IN (SELECT node FROM archived)")
            upgrade(db)
            self.assertFalse(db.execute("SELECT * FROM active_nodes").fetchall())
            self.assertEqual(db.execute("SELECT node FROM archived").fetchone()[0], "hidden")
            db.execute("DELETE FROM archived")
            upgrade(db)
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='archived'").fetchone())
            self.assertEqual(db.execute("SELECT id FROM active_nodes").fetchone()[0], "hidden")

    def test_device_cleanup_recovery(self):
        from ..storage import deletion
        with self.db as db:
            db.execute("CREATE TABLE devices(id TEXT PRIMARY KEY,instance TEXT)")
            db.execute("INSERT INTO devices VALUES(?,?)", ("demo","a"*24))
        with self.assertRaises(RuntimeError), self.db as db:
            db.staged_device = deletion.stage("demo","a"*24)
            raise RuntimeError("回滚")
        self.assertTrue(self.old.is_file())
        deletion.stage("demo","a"*24)
        deletion.recover(self.db)
        self.assertTrue(self.old.is_file())
        deletion.stage("demo","b"*24)
        deletion.recover(self.db)
        self.assertFalse(list((config.DATA/"devices").iterdir()))
