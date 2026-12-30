# 资料平台后端

从项目根目录运行 `python -m uvicorn service.main:app --host 127.0.0.1 --port 4173`，也可使用原有的 `启动资料平台.cmd`。首次部署请先按 [前端说明](../frontend/README.md) 安装依赖并构建前端。部署时需包含 `db/schema.sql`。数据目录和环境变量沿用[原设计](../资料平台设计.md)。

一级目录图标接口 `PUT /api/devices/{device}/nodes/{key}/icon` 需要编辑权限。请求体示例为 `{"icon":"Camera"}`，传 `{"icon":null}` 恢复默认。部署时请保留 `frontend/src/chapterIcons.json`，服务启动时从中读取允许的图标名。新增图标时同步更新前端 `chapterIcons.js` 的组件映射，重新构建前端并重启服务。

删除目录或文章使用 `DELETE /api/devices/{device}/nodes/{key}`。请求体 `{"confirm":true,"parent":null}` 中的 parent 为当前父目录 ID，根目录下填 null。旧库如有隐藏记录，升级时原样保留并继续隐藏，不提供恢复入口。

图片批量上传遇到同名不同内容时返回 409 和 `detail.action=replace`，同时提供冲突文件与 `confirmation`。用户确认后，将原批次连同该字段再次以 multipart 提交。图片允许独立删除。文档按当前目录和文件名动态查图，缺失时展示文件名。

## 按功能查找代码

| 需要修改的内容 | 入口 | 主要实现 |
| --- | --- | --- |
| 启动、路由注册、静态资源 | main.py | api/site.py |
| 会话、修改密码、账号分配 | api/auth.py、api/users.py | services/accounts.py、core/security.py |
| 访客首页、阅读目录、语言回退 | api/reading.py | services/reading.py |
| 设备、可见性、首页排序 | api/devices.py | services/devices.py |
| 设备首页封面、恢复默认图 | api/covers.py | services/covers.py、storage/files.py |
| 工作区、目录树、排序、永久删除 | api/nodes.py | services/nodes.py |
| 上传、预览、发布、版本回退 | api/articles.py | services/articles.py、services/markdown.py |
| 共享图片、缩略图、访问权限 | api/images.py | services/pictures.py |
| 数据库初始化、旧版升级 | db/bootstrap.py | db/schema.sql、db/migrations.py |
| 事务和磁盘文件 | db/connection.py | storage/files.py |

## 开发约定

- 在 `schemas/` 定义请求模型。路由负责解析请求并返回响应，业务规则和 SQL 放在对应的 `services/` 模块。新增路由模块后在 `main.py` 注册。
- 权限依赖集中在 `api/dependencies.py`。公开阅读无需登录，编辑操作用 `editor`，账号分配用 `administrator`。请求来源和大小限制在 `core/middleware.py`。
- 使用同一个请求连接完成权限检查和业务操作。业务函数不自行提交。新文件通过 `db.write_file` 写入，旧文件放入 `db.remove_after_commit`，避免回滚时丢失历史版本。
- 数据根目录由 `core/config.py` 统一解析，默认为 `service/data`。测试使用独立临时目录。路径按设备和直属目录 ID 隔离，改名不会移动文件。
- 修改表结构时同步考虑首次建库和旧库升级。初始化先补齐旧库字段，再判断是否导入样例，最后建立图片索引和迁移历史文件。

## 回归测试

在项目根目录执行以下命令。浏览器测试需要 Chrome，自动使用 4189 端口和临时数据库。

```powershell
python -m unittest discover -s service -t . -v
Set-Location frontend
npm.cmd test
npm.cmd run test:browser
```
