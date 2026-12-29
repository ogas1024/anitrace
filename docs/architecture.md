# AniTrace 系统架构、数据模型与契约设计

> 本文档对应 [requirements.md](./requirements.md)，领域术语严格遵循 [GLOSSARY.md](../GLOSSARY.md)。
> 核心工程目标与 [MarkHub](https://github.com/ogas1024/markhub) 100% 同构：**单容器极低内存（~20–40MB）**、**深度模块接缝**、**SQLite 持久化 Worker Queue 异步解耦外部请求**、**OpenAPI 3.1 单一契约真源**与**本机 Agent（CLI / MCP）零摩擦协作**。

---

## 1. 总体拓扑与运行形态

```mermaid
flowchart LR
    subgraph Local["本机（Mac / 手机浏览器）"]
        Browser["Web UI<br/>(0ms 乐观更新)"]
        Agent["外部 Agent<br/>Claude Code / Antigravity"]
        LocalCLI["anitrace CLI / Stdio MCP<br/>(ANITRACE_URL + Token)"]
    end

    subgraph VPS["Ten0 VPS"]
        Caddy["现有 Caddy HTTPS"]
        subgraph Container["Docker Compose 单容器: anitrace"]
            HTTP["transport/httpapi<br/>Chi + Huma OpenAPI 3.1<br/>+ /mcp Streamable HTTP<br/>+ embed Web 静态资源"]
            Core["internal/core<br/>零框架/零驱动依赖"]
            Store["internal/store<br/>SQLite WAL + FTS5 + sqlc"]
            Worker["internal/worker<br/>SQLite 持久化 Worker Queue"]
        end
        Data[("./data 持久卷<br/>anitrace.db + pre-migrate-backups/")]
        Emby["自部署 Emby<br/>(media-net 内网直连)"]
    end

    subgraph External["外部服务（按服务配置出站代理）"]
        BGM["Bangumi /v0 API"]
        TMDB["TMDB v3 API (可选)"]
        Sites["dmhy / Mikan / Nyaa 单页"]
    end

    Browser -->|HTTPS 443| Caddy
    Agent -->|Stdio / HTTP /mcp| LocalCLI
    LocalCLI -->|HTTPS + Bearer Token| Caddy
    Caddy -->|127.0.0.1:18080| HTTP
    HTTP --> Core
    Worker --> Core
    Core --> Store
    Store --> Data
    Core -->|内网直连| Emby
    Worker -->|内网直连| Emby
    Worker -->|按需走代理| BGM
    Core -->|按需走代理| BGM
    Core -->|按需走代理| Sites
    Worker -->|按需走代理| TMDB
```

**单二进制多角色**：
- `anitrace serve`（VPS 容器入口）：提供内嵌 Web UI、`/api/v1/*`、`/mcp` Streamable HTTP 以及进程内持久化 Worker Queue。
- `anitrace <subcommand>` & `anitrace mcp --stdio`（本机运行）：通过 `ANITRACE_URL` + `ANITRACE_TOKEN` 远程操控 VPS 实例。
- `anitrace admin reset-password` / `anitrace admin reindex`（容器内运维命令）：直连本地 SQLite 执行运维任务。

---

## 2. 目录结构与深度模块接缝

```text
anitrace/
├── GLOSSARY.md                     # 领域术语表
├── AGENTS.md                       # 仓库级 Agent 协作指南
├── mise.toml                       # 统一锁定 go / node / pnpm / sqlc / golangci-lint 与任务
├── sqlc.yaml                       # sqlc 配置
├── Dockerfile                      # 多阶段构建（Node build web → Go CGO_ENABLED=0 静态编译）
├── compose.yaml                    # 单服务极简编排（仅 1 个 ANITRACE_SECRET_KEY）
├── openapi/
│   └── openapi.json                # Go Huma 导出的 OpenAPI 3.1 真源（CI 防漂移）
├── cmd/anitrace/main.go            # 依赖注入与子命令入口
├── internal/
│   ├── domain/                     # 纯领域值对象、枚举、错误语义、导出结构（零第三方依赖）
│   ├── resourceparse/              # 纯文本 8 项资源标签解析器（零网络依赖）
│   ├── mapping/                    # 嵌入式 Fribb/anime-lists + Wikidata 映射表读取器
│   ├── store/                      # SQLite (modernc.org/sqlite) + goose 嵌入式迁移 + sqlc + FTS5
│   │   ├── migrations/             # 0001_init.sql（go:embed 随二进制发布）
│   │   ├── queries/                # sqlc SQL 定义
│   │   └── sqlcgen/                # sqlc 生成的强类型 Go 代码
│   ├── core/                       # 核心业务深模块（零 HTTP 框架、零 SQL 驱动依赖）
│   │   ├── auth.go                 # 单管理员认证、防爆破限流、Session、Bearer API Token
│   │   ├── library.go              # 作品缓存、五态/章节乐观写入入队、本地 FTS5 检索与入库筛选
│   │   ├── footprint.go            # 极简观看足迹记录、按日按作品折叠聚合、年度统计与补记/修改
│   │   ├── resource.go             # 资源来源 inspect 分发、8 项标签确认与保存
│   │   ├── emby_sync.go            # Emby 库快照同步、三层自动匹配、分部切季与可视化手选绑定
│   │   ├── emby_watch.go           # UserData.Played 增量轮询、基线建立、Webhook 唤醒与单向同步
│   │   └── backup.go               # 全量 JSON 导出恢复（严格排除凭据/Session/Token）
│   ├── adapter/                    # 外部 I/O 适配器（每处均可注入测试 Fake）
│   │   ├── crypto/                 # AES-256-GCM 凭据加密（密钥源自 ANITRACE_SECRET_KEY）
│   │   ├── proxyhttp/              # 统一分服务出站代理客户端 + 防 SSRF 保护
│   │   ├── bangumi/                # Bangumi /v0 官方 API 客户端（身份缓存、20/页只读搜索、单次直写）
│   │   ├── emby/                   # Emby 只读 API 客户端（内网直连，不读路径/流地址）
│   │   ├── tmdb/                   # 可选 TMDB v3 搜索客户端
│   │   └── scraper/                # dmhy / Mikan / Nyaa 严格单页标题抓取器
│   ├── worker/                     # 进程内持久化 Worker Queue（消费 SQLite jobs 表 + 定时调度）
│   └── transport/                  # 极薄传输层（零业务逻辑）
│       ├── httpapi/                # Chi + Huma v2（OpenAPI 3.1 + 鉴权 + Webhook + embed web）
│       ├── cli/                    # 远程 HTTP CLI + 容器运维命令
│       └── mcp/                    # 官方 modelcontextprotocol/go-sdk（Streamable HTTP & Stdio）
├── web/                            # 全新极简 React + Vite + Tailwind v4 + shadcn/ui 前端
│   └── src/api/generated/          # openapi-typescript 自动生成
├── deploy/                         # update.sh + systemd timer（拉取式健康检查与自动回滚）
└── scripts/                        # 映射表更新脚本（供 GitHub Actions 定时提 PR）
```

---

## 3. SQLite 数据模型（`0001_init.sql`）

- **驱动与连接池**：`modernc.org/sqlite`（纯 Go，`CGO_ENABLED=0`）；独立写池 `SetMaxOpenConns(1)`（`BEGIN IMMEDIATE`）+ 独立读池 `SetMaxOpenConns(4)`（WAL 无锁并发读）；`store.Open` 在执行未应用迁移前自动 `VACUUM INTO` 至 `./data/pre-migrate-backups/`。
- **主键规范**：带类型前缀的 ULID（如 `wrk_`、`fp_`、`bnd_`、`job_`、`tok_`）。
- **敏感凭据**：Bangumi Token、Emby API Key、TMDB API Key、Webhook Secret、出站代理 URL 全部通过 `ANITRACE_SECRET_KEY` 派生的 **AES-256-GCM** 加密存入 `app_settings`。

核心表设计（精简至 11 张表，相比旧版砍掉 60%+ 冗余表）：

| 表名 | 职责与核心字段 |
|---|---|
| `admin_users` | 单管理员账号（`id`, `username`, `password_hash` Argon2id） |
| `sessions` | Web Cookie Session（`id` 为 token SHA-256, `user_id`, `expires_at`） |
| `api_tokens` | 独立 Bearer Token（`id`, `name`, `scope` `read_only`/`read_write`, `token_prefix`, `token_hash`, `revoked_at`） |
| `app_settings` | 应用配置与加密第三方凭据（`key`, `value_json`, `updated_at`） |
| `works` | Bangumi 动画条目与收藏状态（`id`, `bangumi_subject_id` UNIQUE, `name`, `name_cn`, `image_url`, `summary`, `air_date`, `total_episodes`, `score`, `rank`, `status` 五态或 null, `collected_at`, `bangumi_updated_at`, `tmdb_override`, `tmdb_resolved`, `media_status` 派生缓存列 `in_library`/`missing`/`ambiguous`/`unknown`, `updated_at`）+ `works_fts`（FTS5 trigram 毫秒本地检索） |
| `episodes` | 作品章节缓存与已看状态（`id`, `work_id`, `bangumi_episode_id` UNIQUE, `ep_type`, `sort`, `name`, `name_cn`, `air_date`, `status` `uncollected`/`wish`/`completed`/`dropped`, `updated_at`） |
| `resource_notes` | 作品当前资源备注（`work_id` PK, `source_url`, `source_title`, `tags_json` 8 项结构化标签, `note`, `updated_at`） |
| `emby_items` | Emby 媒体库只读本地快照（`server_id`, `item_id`, `kind` `movie`/`series`/`season`/`episode`, `parent_id`, `series_id`, `name`, `original_name`, `year`, `premiere_date`, `tmdb_id`, `season_number`, `episode_number`, `episode_number_end`, `is_actual`, `user_played` 基线与当前状态, `synced_at`） |
| `media_bindings` | 作品与 Emby 电影或季/集的绑定（`id`, `work_id`, `server_id`, `emby_item_id`, `kind` `movie`/`season`, `tmdb_id`, `season_number`, `episode_start`, `episode_end`, `source` `auto`/`manual`, `confirmed_at`） |
| `footprints` | 极简观看足迹事件表（`id`, `work_id`, `kind` `episode_watched`/`work_completed`, `episode_id` 可空, `episode_sort` 快照, `occurred_date` `YYYY-MM-DD`, `occurred_at` RFC3339, `source` `web`/`emby`/`manual`, `created_at`） |
| `jobs` | 持久化 Worker Queue 任务表（`id`, `kind`, `dedupe_key` 唯一合并键, `payload_json`, `state` `queued`/`running`/`failed`/`succeeded`, `attempts`, `max_attempts`, `run_after`, `last_error`, `created_at`, `updated_at`） |

---

## 4. 关键机制设计

### 4.1 0ms 乐观更新与 Worker Queue 异步写入
1. 用户点击五态（如 `wish → completed`）或点亮某集：
   - 后端单事务（`< 2ms`）更新 `works.status` 或 `episodes.status`、自动写入 `footprints`、并在 `jobs` 表入队一条 `bangumi_write` 任务（同作品/同章节按 `dedupe_key` 自动覆盖合并，只发送最终意图）；HTTP 立即返回最新视图。
   - 前端 TanStack Query 同步执行乐观更新，界面 **0ms 零卡顿**。
2. 后台 Worker 协程消费 `bangumi_write`：
   - 复用启动时缓存的 Bangumi 用户身份（不再每次调 `/v0/me`）；
   - **单次直写**：条目收藏直接 `POST /v0/users/-/collections/{subject_id}`（仅传 `{"type": N}`，官方幂等 upsert，不覆盖评分/标签/短评）；单集直接 `PUT /v0/users/-/collections/-/episodes/{ep_id}`，批量集直接 `PATCH /v0/users/-/collections/{subject_id}/episodes`；
   - 遇网络抖动 / 5xx / 429 自动按 `Retry-After` 或指数退避重试；若 401/403 凭据失效则暂停写队列并在页面顶部温和提示。

### 4.2 Emby 三层高召回匹配与「未入库」计算
1. **库快照同步（`emby_sync`）**：分页拉取授权媒体库内全部 `Movie / Series / Season / Episode`（不读文件路径、流地址或播放 URL），单事务刷新 `emby_items`。
2. **三层匹配策略**：
   - **L1 映射表（内置高覆盖）**：二进制内嵌 `Fribb/anime-lists` + Wikidata 合并映射（`bangumi_subject_id -> tmdb_kind/tmdb_id`）；配套 `.github/workflows/update-mapping.yml` 每月自动拉取上游最新映射并提 PR，确保新番不滞后。
   - **L2 可选 TMDB API + 放宽分季/分部匹配**：无内置映射且配置了 TMDB Token 时按需补查；无 TMDB 映射时回退原名/译名归一化 + 季后缀剥离；同一 TMDB 剧集对应多个 Bangumi 分部时，用 `±14 天` 容差 + 多数正篇集日期锚点投票自动计算 `episode_start..episode_end`（允许个别集缺日期或先行放送偏差）。
   - **L3 可视化手选**：手工绑定保存为 `source='manual'`，后续自动扫描永不覆盖；支持 `Season 00` Specials 与任意连续集区间。
3. **派生 `works.media_status`**：每次 Emby 同步或手工修改绑定后刷新 `works.media_status` 列：
   - Emby 未配置或上次同步失败 → `unknown`；
   - 已有绑定且 `emby_items` 中目标范围内存在实际媒体 → `in_library`；
   - 存在多候选歧义待选 → `ambiguous`；
   - 其余（Emby 同步正常且无匹配媒体）→ **`missing`（未入库）**。列表筛选直接 `WHERE status = ? AND media_status = ?`，毫秒级响应。

### 4.3 Emby 单向播放同步（`emby_watch_poll` + 可选 Webhook 唤醒）
- **零手工逐集绑定**：作品绑定 Emby 电影或某季（含 `episode_start..episode_end`）后，自动按 `episode_number - episode_start + 1` 对应 Bangumi 正篇 `sort` 集号。
- **采集与防误记**：
  - 首次开启时拉取一次指定 Emby 用户的已看状态写入基线，**不触发历史同步**；
  - 此后默认每 5 分钟轮询（或收到可选 Webhook `POST /api/v1/integrations/emby/webhook` 时立刻入队唤醒），只对比 `UserData.Played` 从 `false → true` 的增量变化；
  - 播放测试（`Played=false`）完全忽略；跳过 ED（`>90%`，Emby 标为 `Played=true`）自动识别；
  - 命中后写一条 `source='emby'` 的 `footprints`、更新本地 `episodes.status='completed'` 并入队 `bangumi_write` 同步 Bangumi；若作品当前为 `wish/on_hold` 自动推进为 `watching`；若所有正篇已看，保持 `watching` 供用户在界面一键确认「看过」。

---

## 5. CI/CD、安全与部署契约（对齐 MarkHub）

- **CI（`.github/workflows/ci.yml`）**：使用 `jdx/mise-action` 统一工具链；校验 `sqlc generate`、`openapi/openapi.json`、`web/src/api/generated/` 三处产物 `git diff --exit-code` 零漂移；运行 `golangci-lint`、`go test -race`、`pnpm test/lint/typecheck/build` 与 Docker 构建冒烟测试。
- **Dependabot 自动合并（`.github/workflows/dependabot.yml`）**：对齐 MarkHub，不检出 PR 代码，验证提交签名与 Dependabot trailer 后自动 squash 合并 patch/minor 更新。
- **发布（`.github/workflows/release.yml`）**：推 `v*.*.*` tag 后自动构建推送多架构 GHCR 镜像（`linux/amd64,linux/arm64`）、交叉编译静态二进制（`darwin/arm64`, `darwin/amd64`, `linux/amd64`, `linux/arm64`）并附 SHA-256 校验与 SLSA Build Provenance Attestation。
- **映射表自动保鲜（`.github/workflows/update-mapping.yml`）**：每月定时运行 `scripts/update-mapping` 拉取最新 `Fribb/anime-lists` + Wikidata 快照，有变更自动创建 PR 经 CI 验证。
- **VPS 自动更新**：沿用 [deploy/update.sh](../deploy/update.sh)（systemd timer 定时拉取 GHCR、验证 `/healthz`、失败自动回滚）。
