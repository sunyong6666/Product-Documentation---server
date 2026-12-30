CREATE TABLE IF NOT EXISTS users(
 name TEXT PRIMARY KEY COLLATE NOCASE, password TEXT NOT NULL, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS sessions(
 id TEXT PRIMARY KEY, name TEXT REFERENCES users(name), expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS devices(
 id TEXT PRIMARY KEY, en TEXT NOT NULL, zh TEXT DEFAULT '', visible INTEGER DEFAULT 0,
 cover TEXT DEFAULT 'images/mark.svg', edition TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS nodes(
 id TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id),
 parent TEXT REFERENCES nodes(id), kind TEXT CHECK(kind IN ('folder','article')),
 en TEXT NOT NULL, zh TEXT DEFAULT '', position INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS hierarchy ON nodes(device,parent,position);
CREATE TABLE IF NOT EXISTS revisions(
 id TEXT PRIMARY KEY, node TEXT NOT NULL REFERENCES nodes(id), lang TEXT CHECK(lang IN ('zh','en')),
 author TEXT REFERENCES users(name), created TEXT DEFAULT CURRENT_TIMESTAMP,
 filename TEXT, source TEXT, body TEXT NOT NULL, live INTEGER DEFAULT 0);
CREATE VIEW IF NOT EXISTS active_nodes AS
 SELECT rowid AS sequence,* FROM nodes;
CREATE TABLE IF NOT EXISTS pictures(
 id TEXT PRIMARY KEY, device TEXT NOT NULL REFERENCES devices(id), parent TEXT REFERENCES nodes(id),
 name TEXT NOT NULL, url TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
 size INTEGER NOT NULL, listed INTEGER NOT NULL DEFAULT 1);
-- 同设备同目录内文件名唯一，兼容旧库中未列出的文件。
CREATE UNIQUE INDEX IF NOT EXISTS picture_name ON pictures(device,ifnull(parent,''),name COLLATE NOCASE) WHERE listed=1;
CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY);
-- 同一篇文章每种语言最多有一个当前发布版本。
CREATE UNIQUE INDEX IF NOT EXISTS current_revision ON revisions(node,lang) WHERE live=1;

-- 仅自定义封面时保存原始地址，恢复默认时无需重新导入设备。
CREATE TABLE IF NOT EXISTS device_cover_defaults(
 device TEXT PRIMARY KEY REFERENCES devices(id), original TEXT NOT NULL);

-- 图标随节点保留，移入子目录时隐藏，设备永久删除时一并清理。
CREATE TABLE IF NOT EXISTS node_icons(
 node TEXT PRIMARY KEY REFERENCES nodes(id) ON DELETE CASCADE,
 icon TEXT NOT NULL);
