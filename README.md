# AniTrace

给自己使用的 Bangumi 收藏前端：简洁地查看想看、在看、看过的动画，按需查看当前资源来源和 Emby 入库情况。

**新增需求：** [观看记录与时间线](docs/19-watching-history.md) 的 H00 开发准备已于 2026-10-27 完成协议与核心契约核对，见[准备记录](docs/reviews/h00-history-preparation-2026-10-27.md)；H01 历史与可迁移后端底座已完成本地验收，见[自审](docs/reviews/h01-history-foundation-2026-10-27.md)。H02 状态与观看动作已完成后端本地验收，见[自审](docs/reviews/h02-watching-actions-2026-10-27.md)；H03 页面与两层时间线已完成本地验收，见[自审](docs/reviews/h03-history-ui-2026-10-27.md)；H03 已按体验反馈重做为集数直接操作、轮次时间线与辅助日历，见[重设计记录](docs/reviews/history-experience-redesign-2026-10-27.md)；H04 Bangumi 历史基线也已完成本地验收，见[自审](docs/reviews/h04-bangumi-baseline-2026-10-27.md)；H05 Emby 观看联动已完成本地实现与合成验收，见[使用与边界](docs/22-emby-watching.md)；真实 Webhook 尚未联调；H06 核心本地验收与辅助合成回归已完成，见[验收矩阵](docs/reviews/h06-core-acceptance-2026-10-28.md)。Bangumi 五态保持一致，AniTrace 保存补录、多次观看与可选集记录，页面功能在没有 Emby 时也必须完整可用；Emby 自动采集是可选辅助。

**当前阶段：P5 本地整体验收与首次正式发布完成（2026-10-28）。** A01–A27、观看记录回归、当前 arm64 原生／amd64 仿真容器及恢复通过，见[P5 逐项证据](docs/reviews/p5-release-acceptance-2026-10-28.md)；正式入口为 [anitrace.ogas.work](https://anitrace.ogas.work)，[发布快照](deploy/p5/README.md)记录 NAS 原机、HTTPS、只读同步及恢复证据。正式入口支持登录、Bangumi 收藏同步、动画搜索/详情、五态修改、随机想看、服务端偏好、当前来源/标签与 Emby 人工关联/入库观察；使用 fake 账户完成本地验收，并已完成真实 Bangumi 身份/全量收藏只读检查及当前在看与 Emby 的[单条目只读链路](docs/reviews/p3-real-readonly-2026-10-26.md)；真实收藏／章节写入尚未执行；Emby 基础连接与 `ogas` 观看身份已正式接入，见[使用指南](docs/23-emby-setup.md)；Webhook／自动记录／Agent 尚未启用，Emby 浏览器对象跳转仍未验收。蜜柑/Nyaa 自动取标题仍为可选待办。原媒体墙和资源示范保留为独立本机开发模式。旧代码和当时文档在 `.recovery/2026-10-24-before-example-203241/`，不属于当前开发基线。

示范仅供本机开发，不能部署公网或用作正式认证入口。正式与 demo 数据库有持久身份标记并拒绝混用；正式业务要求 session 或独立 Bearer。P4 已完成本机 Docker、导出导入与恢复验收，见 [P4 自审](docs/reviews/p4-portability-docker-2026-10-26.md)；当前 NAS／公网首发证据见 [P5](docs/reviews/p5-release-acceptance-2026-10-28.md)，真实 BGM 写入和可选媒体联动仍未验。

2026-10-27 按用户对外观与动作节奏的新反馈，接入 shadcn/ui＋Tailwind v4，重做共享按钮／表单与页面／导航动效，并恢复用户偏好的四个原导航图形。当前效果与实际操作演示见[本轮记录](docs/reviews/ui-motion-redesign-2026-10-27.md)；交互测试不等于用户审美验收。

2026-10-25 按用户新要求更新为媒体库式 UI：作品大图、深浅外观、资源摘要与按需展开的编辑面板。查看 [桌面预览](docs/ui-reference-dark.png)、[手机预览](docs/ui-reference-mobile.png) 和 [视觉约定](docs/01-product.md#6-视觉与交互基线)。

同日补充 Flux 方向的 [收藏媒体墙](docs/ui-library-dark.png)、[手机媒体墙](docs/ui-library-mobile.png)、[搜索](docs/ui-search-dark.png) 和 [竖海报详情](docs/ui-work-poster-dark.png)。公开 Bangumi 条目和海报是真实素材，21 部作品的收藏/入库状态是演示数据，搜索仅覆盖该示范集合。支持本地演示状态修改；正式 API 流程已在 P1 接通并以 fake provider 验证，真实账户身份与收藏只读检查已执行，真实写入尚未执行；详情已有外链位置，Emby 对象跳转仅在配置已核对的浏览器模板后启用，真实路由尚未联调。

同日增加 dmhy 标题自动读取与常用资源标签：读取失败可粘贴标题、标签可手工修正，保存时一起替换当前资源。规则与 API 见 [资源标题与标签](docs/11-resource-tags.md)。已有示范数据库先运行下述 `init-demo` 升级到 `0002_resource_tags`，升级前备份；不要重建数据库。

## 反馈与长期维护

手机随手记录问题或灵感到 [GitHub Issues](https://github.com/ogas1024/AniTrace/issues)，只写原话也可以；新反馈进入 Inbox，**记录／整理不自动启动开发**。维护与检查入口见 [CONTRIBUTING](CONTRIBUTING.md) 和 [GitHub 工作流](docs/24-github-workflow.md)。GitHub 保存源码、反馈、CI、私有 GHCR 镜像与发布记录；线上服务仍在现有服务器，发布镜像不自动部署。

## 产品边界

- Bangumi 是第一版的条目与观看状态来源；AniTrace 提供个人界面。
- 没有评论、讨论、动态、小组；评分和排名可选显示。
- 正式页面用同一五态控件管理条目状态与观看轮次；集记录只作历程细节，支持撤销并可取消 Bangumi 单集已看。补录／修正、两层时间线、日历与 v2 导出恢复已接通；一次观看平铺、多次才分组。新模型与验证见[本轮自审](docs/reviews/state-driven-watching-2026-10-27.md)，后续基线导入与总体验收见 [观看记录方案](docs/19-watching-history.md)。
- Emby 和资源来源是辅助信息，不将产品扩展为下载器或媒体管理器。
- Web 优先，Docker 部署到 NAS，经 Ali-0 Caddy 对公网提供服务。
- 整个项目随时可能完全重做：数据结构、领域概念、业务规则、交互流程、UI/UX、前后端、技术栈、API 和导出格式都可重新设计。保留用户选择保留的资料与可验证的迁移／恢复能力，不要求新实现沿用旧结构、逻辑或界面；现有文档与测试不能成为拒绝新需求的理由。

## 执行入口

整个项目遵循 [开发规范](docs/16-engineering-standard.md)；Agent 按 [Git 主动工作流](docs/17-git-workflow.md) 处理日常分支、签名提交、检查点和本地整合，推送与部署按具体授权执行。完整开发入口是 [开发文档总览](docs/00-index.md)，可执行工作见 [任务清单](docs/14-development-tasks.md)。T18 与已授权 T19 首发范围通过；后续按实际使用反馈修订，真实写入与可选联动按具体范围另验。

先读 [AGENTS.md](AGENTS.md)，再按下表阅读。不要凭本 README 开始猜测同步规则。

| 文档 | 解决的问题 |
|---|---|
| [开发文档总览](docs/00-index.md) | 阅读顺序、专题职责和目标/实现的区别 |
| [Git 主动工作流](docs/17-git-workflow.md) | 自动分支/提交/整合、重构检查点、回退、远端授权边界 |
| [项目开发规范](docs/16-engineering-standard.md) | AI 辅助开发流程、代码质量、验证审查和交付要求 |
| [开发指南](docs/12-development-guide.md) | 本地工作流、代码入口、demo 到正式版的替换与重构 |
| [界面实现规范](docs/13-ui-specification.md) | 布局、名称、状态快捷操作、缓存和异常反馈 |
| [开发任务清单](docs/14-development-tasks.md) | T00–T19 的依赖、具体交付物与验收映射 |
| [验证与发布](docs/15-validation-release.md) | 当前覆盖、证据格式、分层交付门槛 |
| [产品与交互](docs/01-product.md) | 用户已确认的需求、页面、默认行为、明确不做什么 |
| [架构与数据](docs/02-architecture-data.md) | 技术基线、模块边界、持久化、数据归属 |
| [外部服务接入](docs/03-integrations.md) | Bangumi 写入与同步、Emby 对应与入库判断 |
| [REST API 契约](docs/04-api.md) | Web 与 Agent 共用的业务接口、数据类型、错误与并发规则 |
| [实施与交接](docs/05-implementation.md) | 分阶段任务、依赖、完成门槛、执行模型提示词 |
| [验收用例](docs/06-acceptance.md) | 可复现的功能、异常、恢复、安全检查 |
| [部署与数据恢复](docs/07-operations.md) | 单用户登录、Docker、Caddy、导出和恢复 |
| [决策与事实来源](docs/08-decisions-sources.md) | 用户决定与工程默认的区别、已核实事实、待部署事项 |
| [Agent REST 接入](docs/09-agent-api.md) | 简单 Bearer 认证、调用示例及媒体栈职责；新增要求待实现验收 |
| [范例与接手指南](docs/10-reference.md) | 先运行哪个例子、代码怎么读、哪些可以复用、哪些必须补完 |
| [资源标题与标签](docs/11-resource-tags.md) | 多来源读取边界、保守解析、人工修正与失败回退 |
| [导出格式 v2](docs/contracts/export-v2.schema.json) | 可独立校验的 JSON Schema |
| [导出示例 v2](docs/contracts/export-v2.example.json) | 合成数据示例，不是真实收藏 |
| [执行进度](docs/STATUS.md) | 接手时先看这里，区分文档、实现、联调、部署 |

## 交给执行模型

可直接使用 [实施文档中的交接提示词](docs/05-implementation.md#给执行模型的提示词)。先运行测试并核对 STATUS，再从首个未完成任务继续；不要拿媒体匹配阻塞收藏主流程。

## 启动本地正式入口

依赖安装见下节；以下在 `backend` 目录执行。使用独立的 `data/production`。首次在项目根目录复制 `config/development.env.example` 为 `config/development.env`（已存在时不覆盖）；示例仅含格式和非秘密配置。本机配置与 `secrets/` 均被 Git 忽略，真实令牌通过 `_FILE` 引用，环境变量由进程读取，不自动加载根目录 `.env`。完整存放、换新与代理步骤见 [凭据与代理](docs/07-operations.md#本地配置与凭据存放)。

```bash
cd backend
uv sync --frozen
mkdir -p data/production
# 已存在时保留本机配置，不重新覆盖。
if [ ! -e ../config/development.env ]; then
  cp ../config/development.env.example ../config/development.env
fi
uv run --frozen python -m app.cli hash-password --output data/production/admin-password-hash
set -a
source ../config/development.env
set +a
uv run --frozen python -m app.cli init
uv run --frozen uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

在另一个终端进入 `frontend`，运行 `pnpm install --frozen-lockfile`、`pnpm dev`，访问 <http://127.0.0.1:5173>。用 `admin` 和刚才交互输入的密码登录，查看连接状态、设置及退出。未配置 Bangumi/Emby 时显示“未配置”；配置文件存在不等于已连接。正式入口已接通收藏媒体墙、搜索和五态修改，不会回退到 demo 数据。配置 Bangumi 时，通过部署配置提供个人 token 文件和 `ANITRACE_BANGUMI_USER_AGENT=ogas/AniTrace/0.1.0`（替换为自己的开发者标识），重启后在设置点击“刷新 Bangumi 收藏”；身份一致的首次完整同步成功前禁止状态写入。开启自动同步时启动后及每 15 分钟只读同步；个人 token 失效不自动刷新或降级匿名。登录截图：[桌面](docs/ui-login-dark.png)、[手机](docs/ui-login-mobile.png)。

`init` 重复执行不会覆盖数据，拒绝已有示范或不明数据库。升级已有正式库前停止应用，保留上述环境后执行 `uv run --frozen python -m app.cli migrate`：先 SQLite backup 到数据目录内 `backups/` 再升级。当前迁移 head 为 `0008_emby_watching`，新增可选 Emby 观看映射、证据、开关与导入回执，并保留既有本地基线与长期去重身份；保留既有历史／长期去重／来源／人工标签／绑定。升级先备份；本轮只验临时副本，现用库未升级。不要直接给旧 demo 库改名。正式启动、health、普通请求都不迁移或灌入数据。

密码轮换用 `hash-password --output <new-file>` 写新文件，通过配置渠道替换后重启，撤销所有旧会话；命令不覆盖已有文件。可选 Agent token 由显式 `ANITRACE_AGENT_TOKEN_FILE` 提供至少 32 随机字节编码成的 URL-safe 值，不与浏览器 cookie 混用；未配置则关闭 Bearer。完整配置与生产 HTTPS 约束见 [运维](docs/07-operations.md)。这些是本地运行步骤，不是部署授权或公网验收。

Emby 配置仍由部署渠道提供（不在浏览器输入 key）。正式设置页可刷新入库状态，详情“关联媒体”搜索电影或系列、选择具体季和可选集范围；保存后先显示未知，完成检查才更新结果。默认每 15 分钟检查已绑定目标，超过 30 分钟的观察不能作为已/未入库筛选依据。浏览器外链配置与核对步骤见 [运维](docs/07-operations.md#emby-浏览器对象链接)。

## 启动本地示范

需要 mise 管理的 Python 3.13.12、Node 24.14.0，以及 uv、pnpm 10.32.1。版本与依赖分别固定在 mise.toml、uv.lock、pnpm-lock.yaml。首次安装依赖需要网络；无需任何真实服务凭据，也不要复制或读取 `.env`。

分别在项目根目录打开两个终端。第一个启动后端：

```bash
cd backend
uv sync --frozen
uv run --frozen python -m app.cli init-demo
uv run --frozen python -m app.demo
```

第二个启动前端：

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev:demo
```

打开 <http://127.0.0.1:5173>，切换在看/想看/看过或搜索，点击海报进入详情；点击“编辑资源”，保存来源/备注，再刷新确认。使用这个确切地址；示范入口限制 Host、Origin 和客户端地址。两个服务都仅监听 127.0.0.1，终端 Ctrl+C 停止。

`init-demo` 显式迁移并建立一条合成条目和 21 条公开作品缓存，数据库为 `backend/data/demo.sqlite3`；重复执行不覆盖已有资源。原合成条目的 Bangumi ID 是虚构值，不得用于真实联调；公开条目的来源见 [示范说明](docs/10-reference.md#媒体墙与搜索范例)。演示收藏状态保存在独立 demo 数据库的 collection_snapshots，支持本地修改；入库状态由 demo 入口临时组装。两者都不是真实账户/媒体观察。应用启动、health 和普通 GET 不自动灌入数据。

## 验证

从项目根目录执行：

```bash
(cd backend && uv run --frozen pytest -q)
(cd frontend && pnpm test)
(cd frontend && pnpm build)
uv run scripts/check_docs.py
```

已验证范围和未完成项见 [STATUS](docs/STATUS.md)。范例检查不能替代完整 A01–A27 验收；生产构建成功也不表示演示客户端可对公网部署。

文档自身可用 `uv run scripts/check_docs.py` 检查：验证本地链接、导出 Schema、合成示例及非法输入。脚本只读仓库；uv 首次运行可能下载声明的校验依赖。

## 导出、导入与恢复

设置页可下载 JSON；也可在 `backend/` 运行以下离线命令。显式数据库路径不要求读取登录或服务凭据。导入/恢复目标必须不存在、父目录已存在；不会覆盖现用库。

```bash
uv run --frozen python -m app.cli export --database data/production/anitrace.sqlite3 --output /tmp/anitrace-export-new.json
uv run --frozen python -m app.cli import --input /tmp/anitrace-export-new.json --database /tmp/anitrace-import-new.sqlite3 --dry-run
uv run --frozen python -m app.cli import --input /tmp/anitrace-export-new.json --database /tmp/anitrace-import-new.sqlite3
uv run --frozen python -m app.cli backup --database data/production/anitrace.sqlite3 --output /tmp/anitrace-backup-new.sqlite3
uv run --frozen python -m app.cli restore --input /tmp/anitrace-backup-new.sqlite3 --database /tmp/anitrace-restore-new.sqlite3
```

设置页「过去看过」可预览并确认 Bangumi 历史基线，只读本地完整收藏快照，不推断日期／次数，也不回写；可在作品时间线中修正日期。预览 15 分钟过期，收藏或历史变动后须重新预览。

JSON 默认导出完整 [v2](docs/contracts/export-v2.schema.json)，保留历史时间精度、轮次、撤销和去重身份；离线导入同时接受 [旧 v1](docs/contracts/export-v1.schema.json)，新增历史默认空，格式转换不会创建“曾看过”基线。紧凑 JSON 输入／输出都受 20 MiB 保护，超限使用完整 SQLite 备份。JSON 只含可迁移业务数据；backup 必须连同 `.manifest.json` 保存，可能含私人会话/操作记录。恢复撤销会话、清观察缓存并保留未决写入供只读确认；导入后的收藏是待同步快照，不会推送到 Bangumi。独立目录恢复时以 `ANITRACE_AUTO_SYNC=false` 启动，先核对再切换。详见 [恢复契约](docs/07-operations.md)。

## Docker 正式运行

[Docker 运行手册](docs/18-container-runbook.md) 包含固定摘要构建、Compose 文件 secrets、非 root 数据权限、升级前备份和隔离恢复命令。镜像同时提供静态页面/API，单 worker；health 不依赖外部服务。不会使用 demo 入口或开发服务器。

本机验收可复现：

```bash
docker build -t anitrace:p4-local .
(cd backend && uv run --frozen ../scripts/verify_container.py)
```

该脚本只使用临时目录、合成凭据和回环端口；NAS/Caddy 与公网首次发布另有 [P5 实际证据](docs/reviews/p5-release-acceptance-2026-10-28.md)，本轮沿用现有 DNS。生产启动步骤与部署前输入见运行手册。
