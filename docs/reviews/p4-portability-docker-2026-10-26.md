# P4 数据迁移与 Docker 自审

日期：2026-10-26；任务 T15–T17；分支 `codex/p4-portability-docker`，起点 `e538d67`。同一 Agent 自审，无独立审查。仅临时数据库、合成凭据和 fake provider；现用数据库、真实服务、Homelab 与远端未修改。

## 验收结果

| 验收 | 证据与实际结果 |
|---|---|
| A20 | `test_roundtrip_preserves_identity_tags_bindings_preferences`：Schema 校验→新库→再导出语义相等；work/外部身份、收藏快照、当前来源原文/人工 720p、绑定、偏好保真。旧草案补空标签；已退出收藏仍导出。HTTP/CLI 共用一致性读事务，不联网取标题、不重解析 |
| A21 | 版本、重复 UUID/subject/binding、状态矛盾、逆向范围、含凭据 URL、额外字段、20 MiB 限制和重复 JSON 键拒绝；dry-run 零写入；已有目标和旁文件拒绝；模拟发布失败无半成品。真实子进程离线 CLI 往返通过 |
| A22 | 保持活跃连接和已提交 WAL 的真实临时文件，经 SQLite backup→带版本/摘要清单→隔离新目录恢复；integrity/外键通过，导出语义相等。恢复撤销全部 session、清观察、失效旧同步基线；未决写入保留 uncertain。fake Bangumi 中先制造已写入但丢响应，再恢复、只读同步确认成功，恢复后的写请求为 0。篡改摘要拒绝且不留下新库 |
| A23 | Dockerfile build check 无警告，实际构建/运行 Linux arm64 镜像。Compose 临时目录与合成 secret：非 root、只读根、health、静态页面与 API/静态资源 404、本机 TLS 反代登录/Secure cookie/Origin、偏好重启持久化、备份/独立恢复后旧会话 401。未知迁移版本拒绝启动，无 Uvicorn。另注入 Alembic 失败验证旧版本备份/清单存在、源库版本和完整性保留 |
| A17/A25 增量 | export 401、demo header 无效、Bearer 可用、no-store/附件头、OpenAPI 认证沿用正式依赖；原有认证/CSRF/Agent 回归通过 |
| UI | 实际容器静态构建登录→设置→下载 JSON；慢请求按钮禁用，合成 503 错误只发送一次请求并保留页面，可再试。390/320px 无横向溢出。截图为合成临时恢复实例：[桌面](../ui-p4-export-desktop.png)、[手机](../ui-p4-export-mobile.png) |

## 实现取舍与自审修正

- JSON Schema 是 `docs/contracts/export-v1.schema.json`，运行镜像复制同一文件；新增锁定 jsonschema 运行依赖，不维护重复的手写导出契约。错误只显示字段路径/类别，不回显输入。
- 离线 CLI 不需要服务凭据；显式 `--database` 或仅 ANITRACE_DATA_DIR 定位。新库导入先在同目录临时数据库完成事务、检查并合并 WAL，最后用不覆盖的原子 link 发布；不合并已有库。
- 原 v1 草案允许 null 运维时间，当前表不接受 null：缺元数据检查时间存为 1970 年过期标记，缺来源更新时间存为导入时间。用户内容、关联、创建/确认时间保留；无数据库结构变化，head 仍是 `0004_emby_media`。
- 导入/恢复清除远端同步基线，保留绑定服务器身份；`has_collection_snapshot` 让导入后仍可浏览本地收藏，不把缓存当在线已确认。新写入仍须身份一致的全量同步。
- 基础镜像按版本和多架构索引摘要固定，pnpm/uv 使用锁文件；前端和 Python 依赖分阶段构建，最终不含 Node/uv/测试/示范数据。非 root，入口拒绝 UID 0；Compose 的只读根、capabilities、no-new-privileges、文件 secrets、受限 tmpfs、PID/内存/CPU/日志、init/退出宽限已配置。
- 自审发现并修正：导入快照被首次同步引导遮住；构建上下文最初带入本机依赖，改为源码白名单和显式排除；API 之外按静态文件种类设置缓存，避免 SPA 吞 API 404；迁移备份补版本清单。构建最终版本后再跑容器验收。新增退出检查原先误以为必须是 0；核对锁定 Uvicorn 源码发现其完成 lifespan shutdown 后重新触发 SIGTERM，故正常退出为 143。验收同时要求本次新增 Application shutdown complete 日志并排除 SIGKILL，不能仅凭退出码判断。
- SQLite 备份清单用流式 SHA-256，恢复只校验并恢复暂存的同一份字节；不先校验路径后再从可变来源恢复。

## 检查命令

- `UV_CACHE_DIR=/tmp/anitrace-doc-uv-cache uv run --directory backend --frozen --offline pytest -q`：276 passed（P4 新增 18），保留原有一条 Starlette/httpx 上游弃用警告；套件禁止真实 HTTP。
- `pnpm --dir frontend test`：25 passed；`pnpm --dir frontend build`：TypeScript strict/Vite 通过。
- `shellcheck docker/entrypoint.sh`、`docker build --check .`、`docker build -t anitrace:p4-local .` 通过。
- `(cd backend && uv run --frozen ../scripts/verify_container.py)`：实际容器验收通过；测试只在回环网络生成自签 TLS 测试证书，未关闭应用出站 TLS 验证。
- 文档 Schema/合法与非法示例/本地链接、`git diff --check` 结果见 STATUS 最终记录。

## 未执行

NAS/Caddy/DNS/公网、真实 Bangumi/Emby/115 请求与写入、本机生产数据迁移、amd64 实际构建运行、镜像仓库发布、漏洞扫描、CI、远端 PR/推送均未执行。多架构基础镜像摘要不等于两种架构都已运行验收。后续 T18/P5 做整体矩阵，部署需独立授权及实际域名/端口/代理/备份输入。
