# AniTrace

极简、零社区噪音、毫秒级响应的个人 Bangumi 追番前端与 Emby 媒体库联动工具。

单 Go 二进制内嵌极简 4 页 React Web UI，集成持久化 SQLite Worker Queue、远程 CLI 与官方 Go MCP Server（`/mcp` Streamable HTTP & 本机 `--stdio` 透传），单容器常驻内存约 20–40MB。

## 核心能力

- **收藏墙（0ms 乐观更新）**：五态切换（支持想看直跳看过）、本地 FTS5 毫秒过滤、Bangumi 全站只读搜索（20 条/页）、Emby 入库四态筛选（`全部 / 未入库 / 已入库 / 待确认`）、在看为空随机推荐 3 部想看。
- **观看足迹 `/history`**：扁平事件模型，按「日期 + 作品」自动折叠聚合，支持按年/月浏览、年度汇总、改日期、删除与手动补记。
- **作品详情 `/works/:id`**：轻量章节格与批量标看、末集已看提示一键标为看过、8 项结构化资源标签与 `dmhy` / `Mikan` / `Nyaa` 单页抓标题、可视化 Emby 季/集手动绑定（含 `Season 00` Specials 与起止集号）。
- **Emby 媒体库联动**：内网直连只读同步媒体快照、嵌入式 `Fribb/anime-lists` + Wikidata 映射表与 `±14 天` 多数集锚点切分季、单向 `UserData.Played` 播放同步与可选 Webhook 即时唤醒。
- **统一出站代理与备份 / Agent**：设置页统一加密保存 HTTP/SOCKS5 代理并按服务分流；一键全量 JSON 导出/空库恢复（严格不含凭据/Token）；自带远程 CLI 与 MCP 工具（区分 `read_only` / `read_write`）。

## 快速开始

### Docker Compose（生产部署）

准备 `ANITRACE_SECRET_KEY`（至少 16 字节随机字符串）与 `./data` 目录后启动：

```bash
mkdir -p data
export ANITRACE_SECRET_KEY="$(openssl rand -hex 32)"
docker compose up -d
```

打开 `http://127.0.0.1:18080`（或经 Caddy 反代 HTTPS 域名）完成单管理员初始化，并在设置页配置 Bangumi / Emby / 代理。

### 本地开发

使用 [mise.toml](mise.toml) 锁定 Go、Node、sqlc 与 golangci-lint：

```bash
mise install
pnpm --dir web install --frozen-lockfile

# 终端 1：Go API + Worker
mise run dev-api

# 终端 2：Vite 开发服务器（自动代理 /api、/healthz、/mcp）
mise run dev-web
```

运行全量本地 CI 校验（契约防漂移 + Go lint/race tests + Web lint/typecheck/test/build + ShellCheck）：

```bash
mise run check
```

## 文档入口

| 主题 | 文档 |
|---|---|
| 领域词表 | [GLOSSARY.md](GLOSSARY.md) |
| 产品需求与验收用例（D1–D13 / A01–A10） | [docs/requirements.md](docs/requirements.md) |
| 系统架构、数据模型与 CI/CD | [docs/architecture.md](docs/architecture.md) |
| 分会话重构计划 | [docs/plan.md](docs/plan.md) |
| 日常协作、发版与 VPS 自动更新 | [docs/workflow.md](docs/workflow.md) · [AGENTS.md](AGENTS.md) |
| 完整文档索引 | [docs/README.md](docs/README.md) |
