# AniTrace Go 重构分会话开发计划（v0.7 里程碑）

> 本文档将 AniTrace 的 Go 彻底重构拆分为**「单会话可闭环、1 切片 = 1 Issue = 1 PR」**的垂直切片。
> 配合仓库内 [.agents/skills/run-plan/SKILL.md](../.agents/skills/run-plan/SKILL.md) 使用：新开会话只需说 **「按计划继续」**（默认执行 `#1 首要任务`）或 **「做 S1」**。
> 详细领域词表见 [GLOSSARY.md](../GLOSSARY.md)，需求与架构见 [requirements.md](./requirements.md) 与 [architecture.md](./architecture.md)。

---

## 0. 当前状态与待办队列（实时维护）

### 首要任务（默认执行）

- 暂无（`v0.7` 里程碑全部 6 个切片 `S1–S6` 已完成，准备合并并打标发布 `v0.7.0`）

### 其他已解锁（可指定执行或并行）

- 暂无

### 后续待解锁队列

- 暂无（后续日常迭代回归 `/feedback` + `/iterate` 流程）

### 已完成

- **S1**（#107 / PR #108）：Go 后端骨架、SQLite + `sqlc` + `goose`、安全底座、加密配置、出站代理与持久化 Worker Queue
- **S2**（#109 / PR #110）：Bangumi `/v0` 适配器、0ms 乐观写 + Worker Queue 异步直写、20/页只读搜索、极简观看足迹 `/history` 聚合与年度统计
- **S3**（#111 / PR #112）：8 项资源标签纯文本解析器、dmhy / Mikan / Nyaa 单页抓取器与资源备注 CRUD
- **S4**（#113 / PR #114）：Emby 本地库快照、嵌入式 Fribb+Wikidata 映射表与每月自动更新 PR 工作流、三层高召回分季匹配与可视化手选绑定、`未入库` 四态筛选、`UserData.Played` 单向播放同步与 Webhook 唤醒
- **S5**（#115 / PR #116）：版本化全量 JSON 导出与空库恢复（严格排除凭据/Session/Token/密码哈希）、远程 HTTP CLI 与容器运维命令（`admin reset-password/reindex`）、官方 Go MCP SDK（VPS Streamable HTTP `/mcp` + 本机 `anitrace mcp --stdio` 透传桥接）与 A09/A10 验收测试
- **S6**（#117）：全新极简 4 页 React `web/` 前端（OpenAPI 自动生成客户端 + 0ms 乐观更新）、Go 二进制内嵌 `web/dist`、全面切换 `Dockerfile`/`compose.yaml`/`mise.toml`/CI/Release/CodeQL/`deploy/update.sh` 与清理旧 Python `backend/` 及旧 `frontend/`

---

## 1. 会话依赖拓扑（DAG）

```mermaid
flowchart LR
    S1["S1<br/>Go 骨架 / SQLite / 鉴权<br/>加密设置 / 代理 / Worker Queue"]
    S2["S2<br/>Bangumi 乐观写与同步<br/>20/页搜索 / 观看足迹"]
    S3["S3<br/>8 项资源标签解析<br/>dmhy / Mikan / Nyaa 抓取"]
    S4["S4<br/>Emby 库快照与高召回匹配<br/>未入库筛选 / 单向播放同步"]
    S5["S5<br/>远程 CLI / Go MCP Server<br/>JSON 导出与恢复"]
    S6["S6<br/>全新 4 页极简 web/<br/>切换部署与清理旧代码 → v0.7.0"]

    S1 --> S2
    S1 --> S3
    S2 --> S4
    S2 --> S5
    S3 --> S5
    S4 --> S5
    S2 --> S6
    S3 --> S6
    S4 --> S6
    S5 --> S6
```

> **并行提示**：`S1` 合并后，`S2` 与 `S3` 互不阻塞可并行；`S2` 合并后进入 `S4`；`S2 + S3 + S4` 齐备后进入 `S5`，最终由 `S6` 基于完整 OpenAPI 3.1 契约交付全新极简前端并切换部署上线。

---

## 2. 切片规格清单

### S1：Go 骨架、SQLite 底座、单管理员鉴权、出站代理与持久化 Worker Queue

- **分支建议**：`feat/s1-go-foundation`
- **交付范围**：
  1. 初始化 `go.mod`、`sqlc.yaml`、`.golangci.yml`、`cmd/anitrace/main.go` 与 `internal/{domain,store,core,adapter,worker,transport/httpapi}` 骨架；同步 `AGENTS.md` 与 `mise.toml` 增加 Go 工具链（过渡期不破坏旧 Python 直到 S6 正式切换）。
  2. `internal/store/migrations/0001_init.sql`（全部 11 张核心表 + `works_fts` FTS5 trigram）+ `goose` 嵌入迁移 + `store.Open` 迁移前自动 `VACUUM INTO` 快照 + WAL 读写分离连接池。
  3. `internal/adapter/crypto`（AES-256-GCM 凭据加密，基于 `ANITRACE_SECRET_KEY`）与 `internal/adapter/proxyhttp`（分服务 HTTP/SOCKS5 出站代理 + 防 SSRF）。
  4. `internal/core/auth.go`：单管理员初始化/登录限流/Argon2id/HttpOnly Session、可命名可吊销 Bearer API Token（`read_only` / `read_write`）、`GET/PUT /api/v1/settings`（加密保存代理与偏好）。
  5. `internal/worker`：SQLite 持久化 Worker Queue（`jobs` 表轮询、`dedupe_key` 合并、指数退避重试、优雅停机）。
  6. `Chi + Huma v2` 服务壳 + `/healthz` + `anitrace openapi` 导出 `openapi/openapi.json`，覆盖 **A01** 测试；补齐 `.github/workflows/dependabot.yml` 签名自动合并配置。

---

### S2：Bangumi 极速追番核心与极简观看足迹

- **分支建议**：`feat/s2-bangumi-and-footprints` · **前置**：`S1`
- **交付范围**：
  1. `internal/adapter/bangumi`：官方 `/v0` 客户端（带合规 UA、启动缓存 `/v0/me`、分页收藏/章节拉取、单次直写 `POST` 收藏与 `PUT/PATCH` 章节、每页 20 条只读搜索、429 `Retry-After` 冷却）。
  2. `internal/core/library.go`：
     - Bangumi 连接配置校验（加密存库）与后台周期同步（15 分钟）；
     - 收藏墙分页查询（支持五态、本地 FTS5 毫秒检索、`media_status` 过滤、在看为空随机推荐 3 部想看）；
     - 五态切换（支持 `wish → completed` 直达）与单集/累计标看：单事务落库 + 写足迹 + 入队 `bangumi_write`（同目标合并去重），立即返回。
  3. `internal/core/footprint.go`：
     - 自动记录 `episode_watched` 与 `work_completed` 足迹；
     - `/api/v1/footprints` 按「日期 + 作品」自动折叠聚合（如 `EP 1–12 · 已看完`），支持按年/月筛选与年度汇总统计；
     - 支持修改日期、删除误操作、手动补记一条完成记录；首次全量同步 Bangumi 不灌入历史旧“看过”。
  4. 注册对应 Huma OpenAPI 端点并更新 `openapi/openapi.json`，编写覆盖 **A02、A03、A04** 的离线 Mock 集成测试。

---

### S3：资源来源管理（8 项标签解析 + dmhy / Mikan / Nyaa 抓取）

- **分支建议**：`feat/s3-resource-notes` · **前置**：`S1`
- **交付范围**：
  1. `internal/resourceparse`：完整移植 8 项结构化标签纯文本解析规则（发布组、分辨率、片源、视频编码、位深、音频编码、字幕语言、字幕封装 + 解析提示），附带覆盖全角/冲突/联合发布/反例的完整单测。
  2. `internal/adapter/scraper`：单页公开 HTML 标题抓取分发器，支持 `dmhy`、`Mikan`、`Nyaa`（严格 URL 校验、禁重定向、限体积 1 MiB 与超时 8s、独立走资源站出站代理、不携任何凭据）。
  3. `internal/core/resource.go` 与 HTTP 端点：`POST /api/v1/resources/inspect`（URL 或纯文本标题二选一）、`PUT /api/v1/works/{id}/resource`（全量替换保存，人工修正永不被覆盖）。
  4. 更新 `openapi/openapi.json`，编写覆盖 **A05** 的单测与 Mock 集成测试。

---

### S4：Emby 媒体库联动、三层高召回匹配与单向播放同步

- **分支建议**：`feat/s4-emby-integration` · **前置**：`S2`
- **交付范围**：
  1. `internal/mapping` + `scripts/update-mapping` + `.github/workflows/update-mapping.yml`：合并 `Fribb/anime-lists` 与 Wikidata 生成精简嵌入式映射快照，并配置每月定时自动提 PR 更新工作流。
  2. `internal/adapter/emby`（内网直连只读客户端，不读文件路径/流地址）+ `internal/adapter/tmdb`（可选 TMDB v3 补查）。
  3. `internal/core/emby_sync.go`：
     - Emby 授权库全量影片/季/集快照同步至 `emby_items`；
     - 三层自动匹配（内置映射表 → 可选 TMDB API / 名称剥离 → `±14 天` 多数集锚点投票切季切分部）；
     - 详情页可视化手选绑定 API（列出 Series → Season 含 `Season 00` → 预览实际集列表，保存 `source='manual'` 永不被自动扫描覆盖）；
     - 自动刷新 `works.media_status`（`in_library` / `missing` / `ambiguous` / `unknown`），确保 Emby 同步正常时无匹配即「未入库」。
  4. `internal/core/emby_watch.go`：
     - 绑定季/范围自动推导单集对应（零手工逐集映射）；
     - 首次开启建立 `UserData.Played` 基线；定时轮询（默认 5 分钟）+ 可选 Webhook（`POST /api/v1/integrations/emby/webhook`，支持 URL Token 与 Header Secret）立即唤醒；
     - 仅认 `Played == true`（测试播放忽略、跳过 ED 计入），自动写足迹 + 入队同步 Bangumi 单集 + 将 `wish/on_hold` 推进为 `watching`（末集保持 `watching` 不自动完结）。
  5. 更新 `openapi/openapi.json`，编写覆盖 **A06、A07、A08** 的完整离线集成测试。

---

### S5：远程 CLI、官方 Go MCP Server 与全量 JSON 备份恢复

- **分支建议**：`feat/s5-cli-mcp-backup` · **前置**：`S2`, `S3`, `S4`
- **交付范围**：
  1. `internal/core/backup.go`：版本化全量 JSON 导出与空库恢复（覆盖作品、章节、资源备注、手动/自动绑定、观看足迹，严格排除 Session、API Token、密码哈希与加密凭据）。
  2. `internal/transport/cli`：远程 CLI（`anitrace works list --media missing`、`anitrace footprints --year 2026`、`anitrace sync`、`anitrace export` 等）+ 容器内运维命令（`anitrace admin reset-password/reindex`）。
  3. `internal/transport/mcp`：官方 Go MCP SDK（VPS Streamable HTTP `/mcp` + 本机 `anitrace mcp --stdio` 透传桥接），暴露查收藏/筛未入库/查足迹做总结/读写资源备注/触发同步工具，严格执行 `read_only` / `read_write` 权限隔离与禁止删库/改凭据红线。
  4. 覆盖 **A09、A10** 的完整集成测试。

---

### S6：全新 4 页极简前端 `web/`、部署切换与清理旧栈（发布 `v0.7.0`）

- **分支建议**：`feat/s6-web-and-cutover` · **前置**：`S2`, `S3`, `S4`, `S5`
- **交付范围**：
  1. 新建 `web/`（React + Vite + Tailwind v4 + shadcn/ui + TanStack Query + `openapi-typescript` 自动生成 `web/src/api/generated/`），延续暗色石墨 + 海报优先美学：
     - **收藏墙**（五态切换、Emby 四态筛选、本地秒搜 + 站外 20/页搜索、在看为空随机 3 部、0ms 乐观状态切换）；
     - **足迹 `/history`**（按日期+作品自动折叠时间线、年/月筛选、年度统计摘要、改日期/删除/手动补记）；
     - **作品详情 `/works/:id`**（五态一键切、末集已看提示标为看过、轻量章节格与看到第 N 集、当前资源 8 项标签编辑器与 dmhy/Mikan/Nyaa 抓取和快捷搜片、可视化 Emby 季/集绑定弹窗含 `Season 00`）；
     - **设置 `/settings`**（Bangumi / Emby / TMDB 连接与开关、统一分服务出站代理、Webhook 信息、异步队列状态、API Token 管理、JSON 导出恢复）。
  2. 将 `web/dist` 嵌入 Go 二进制（`internal/transport/httpapi/webdist/`）。
  3. 全面切换 `Dockerfile`、`compose.yaml`、`mise.toml`、`.github/workflows/{ci,codeql,release}.yml`、`deploy/update.sh` 与 `AGENTS.md` 对齐 MarkHub；移除旧 Python `backend/`、旧 `frontend/` 与旧 `docker/entrypoint.sh`。
  4. 运行全量 `mise run check`（Go lint + race tests + 契约防漂移 + Web lint/typecheck/test/build + Docker 冒烟构建），清理旧文档引用后合并并打标 `v0.7.0`。
