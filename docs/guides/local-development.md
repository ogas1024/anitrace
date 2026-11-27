# 本地运行与数据工具

正式运行、示范与离线数据操作使用独立目录。先看 [开发指南](development.md)。

## 启动本地正式入口

依赖安装见下节；以下在 `backend` 目录执行。使用独立的 `data/production`。首次在项目根目录复制 `config/development.env.example` 为 `config/development.env`（已存在时不覆盖）；示例仅含格式和非秘密配置。本机配置与 `secrets/` 均被 Git 忽略，真实令牌通过 `_FILE` 引用，环境变量由进程读取，不自动加载根目录 `.env`。完整存放、换新与代理步骤见 [凭据与代理](operations.md#本地配置与凭据存放)。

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

在另一个终端进入 `frontend`，运行 `pnpm install --frozen-lockfile`、`pnpm dev`，访问 <http://127.0.0.1:5173>。用 `admin` 和刚才交互输入的密码登录，查看连接状态、设置及退出。未配置 Bangumi/Emby 时显示“未配置”；配置文件存在不等于已连接。正式入口已接通收藏媒体墙、搜索和五态修改，不会回退到 demo 数据。配置 Bangumi 时，通过部署配置提供个人 token 文件和 `ANITRACE_BANGUMI_USER_AGENT=ogas/AniTrace/0.1.0`（替换为自己的开发者标识），重启后在「设置 → 服务连接」点击 Bangumi 的「刷新收藏」；身份一致的首次完整同步成功前禁止状态写入。开启自动同步时启动后及每 15 分钟只读同步；个人 token 失效不自动刷新或降级匿名。登录截图：[桌面](../ui-login-dark.png)、[手机](../ui-login-mobile.png)。

`init` 重复执行不会覆盖数据，拒绝已有示范或不明数据库。升级已有正式库前停止应用，保留上述环境后执行 `uv run --frozen python -m app.cli migrate`：先 SQLite backup 到数据目录内 `backups/` 再升级。当前迁移 head 为 `0008_emby_watching`，新增可选 Emby 观看映射、证据、开关与导入回执，并保留既有本地基线与长期去重身份；保留既有历史／长期去重／来源／人工标签／绑定。升级先备份，在临时副本验证后再按授权处理现用库。不要直接给旧 demo 库改名。正式启动、health、普通请求都不迁移或灌入数据。

密码轮换用 `hash-password --output <new-file>` 写新文件，通过配置渠道替换后重启，撤销所有旧会话；命令不覆盖已有文件。可选 Agent token 由显式 `ANITRACE_AGENT_TOKEN_FILE` 提供至少 32 随机字节编码成的 URL-safe 值，不与浏览器 cookie 混用；未配置则关闭 Bearer。完整配置与生产 HTTPS 约束见 [运维](operations.md)。这些是本地运行步骤，不是部署授权或公网验收。

Emby 初始配置由部署渠道提供，也可在「设置 → 服务连接」验证并保存连接。正式设置页可刷新入库状态，详情“关联媒体”搜索电影或系列、选择具体季和可选集范围；保存后先显示未知，完成检查才更新结果。默认每 15 分钟检查已绑定目标，超过 30 分钟的观察不能作为已/未入库筛选依据。浏览器外链配置与核对步骤见 [运维](operations.md#emby-浏览器对象链接)。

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

`init-demo` 显式迁移并建立一条合成条目和 21 条公开作品缓存，数据库为 `backend/data/demo.sqlite3`；重复执行不覆盖已有资源。原合成条目的 Bangumi ID 是虚构值，不得用于真实联调；公开条目的来源见 [示范说明](../archive/demo-foundation.md#媒体墙与搜索范例)。演示收藏状态保存在独立 demo 数据库的 collection_snapshots，支持本地修改；入库状态由 demo 入口临时组装。两者都不是真实账户/媒体观察。应用启动、health 和普通 GET 不自动灌入数据。

## 验证

从项目根目录执行：

```bash
(cd backend && uv run --frozen pytest -q)
(cd frontend && pnpm test)
(cd frontend && pnpm build)
uv run scripts/check_docs.py
```

已验证范围和未完成项见 [STATUS](../STATUS.md)。按改动选择 [验证范围](../maintainers/verification.md)；生产构建成功不表示演示客户端可对公网部署。

文档自身可用 `uv run scripts/check_docs.py` 检查：验证本地链接、导出 Schema、合成示例及非法输入。脚本只读仓库；uv 首次运行可能下载声明的校验依赖。

## 导出、导入与恢复

在「设置 → 观看资料」可下载 JSON；也可在 `backend/` 运行以下离线命令。显式数据库路径不要求读取登录或服务凭据。导入/恢复目标必须不存在、父目录已存在；不会覆盖现用库。

```bash
uv run --frozen python -m app.cli export --database data/production/anitrace.sqlite3 --output /tmp/anitrace-export-new.json
uv run --frozen python -m app.cli import --input /tmp/anitrace-export-new.json --database /tmp/anitrace-import-new.sqlite3 --dry-run
uv run --frozen python -m app.cli import --input /tmp/anitrace-export-new.json --database /tmp/anitrace-import-new.sqlite3
uv run --frozen python -m app.cli backup --database data/production/anitrace.sqlite3 --output /tmp/anitrace-backup-new.sqlite3
uv run --frozen python -m app.cli restore --input /tmp/anitrace-backup-new.sqlite3 --database /tmp/anitrace-restore-new.sqlite3
```

「设置 → 观看资料 → 过去看过」可预览并确认 Bangumi 历史基线，只读本地完整收藏快照，不推断日期／次数，也不回写；可在作品时间线中修正日期。预览 15 分钟过期，收藏或历史变动后须重新预览。

JSON 默认导出完整 [v2](../contracts/export-v2.schema.json)，保留历史时间精度、轮次、撤销和去重身份；离线导入同时接受 [旧 v1](../contracts/export-v1.schema.json)，新增历史默认空，格式转换不会创建“曾看过”基线。紧凑 JSON 输入／输出都受 20 MiB 保护，超限使用完整 SQLite 备份。JSON 只含可迁移业务数据；backup 必须连同 `.manifest.json` 保存，可能含私人会话/操作记录。恢复撤销会话、清观察缓存并保留未决写入供只读确认；导入后的收藏是待同步快照，不会推送到 Bangumi。独立目录恢复时以 `ANITRACE_AUTO_SYNC=false` 启动，先核对再切换。详见 [恢复契约](operations.md)。

## Docker 正式运行

[Docker 运行手册](containers.md) 包含固定摘要构建、Compose 文件 secrets、非 root 数据权限、升级前备份和隔离恢复命令。镜像同时提供静态页面/API，单 worker；health 不依赖外部服务。不会使用 demo 入口或开发服务器。

本机验收可复现：

```bash
docker build -t anitrace:p4-local .
(cd backend && uv run --frozen ../scripts/verify_container.py)
```

该脚本只使用临时目录、合成凭据和回环端口。Ten0 的生产更新步骤见[发布手册](../maintainers/releases.md#更新现用服务)。早期 Home NAS 的首次公网上线见 [P5 验收记录](../reviews/p5-release-acceptance-2026-10-28.md)。
