# Docker 本地运行与部署准备

P4 提供的正式镜像已经过本机合成数据验收；NAS、Caddy、DNS 与公网发布仍需单独授权。一个容器、一个 Uvicorn worker，同时提供 API 和前端静态文件；不是示范入口。

2026-10-28 已完成 P5 当前 `0008` 镜像的 arm64 原生／amd64 本机仿真验收，含页面 v2 历史保真、重启／恢复、旧 P4 备份升级和失败停止；见[P5 证据](reviews/p5-release-acceptance-2026-10-28.md)。NAS 原机和公网仍未执行。用户确认域名 `anitrace.ogas.work`，具体镜像、Compose、私有 overlay 端口与回滚候选见[发布方案](../deploy/p5/README.md)。

## 构建与启动

以下在项目根目录执行，需要 Docker Engine/Compose。示例 Origin 必须在实际部署时换为最终 HTTPS 地址；本轮未选择生产域名或开放端口。

```bash
docker build --check .
docker build -t anitrace:local .
mkdir -p data secrets
chmod 700 data secrets
# 已存在时不覆盖。
if [ ! -e config/docker.env ]; then
  cp config/docker.env.example config/docker.env
fi
# 用宿主机普通用户运行，bind 数据和 0600 secret 可直接读取。
export ANITRACE_UID="$(id -u)"
export ANITRACE_GID="$(id -g)"
docker run --rm -it --user "$ANITRACE_UID:$ANITRACE_GID" \
  --mount "type=bind,source=$PWD/secrets,target=/secrets" \
  anitrace:local python -m app.cli hash-password --output /secrets/admin-password-hash
docker compose --env-file config/docker.env config --quiet
docker compose --env-file config/docker.env up -d --no-build --wait
docker compose --env-file config/docker.env ps
```

不要使用 UID 0；入口会拒绝。NAS 如使用专用 UID/GID 10001，需先由部署渠道把新建的数据目录和秘密文件所有权设置给该身份。Compose 文件 secret 在本地是 bind 文件，不保证按 `uid/gid/mode` 重映射；不能将 chmod 777 当作解决办法。现有数据迁入、所有权变更和正式部署不由上述开发验收代办。

默认仅发布 `127.0.0.1:18080`。Ali-0 在另一台服务器，无法直接访问 NAS 的回环端口；部署时明确 NAS 可达的监听地址、宿主端口、受限防火墙和可信代理 CIDR 后才改 `ANITRACE_BIND_ADDRESS`。不使用 host 网络或 Docker socket 挂载。`ANITRACE_PUBLIC_ORIGIN` 只接受一个 HTTPS Origin；普通浏览器直接访问 HTTP 端口不能替代正式 HTTPS 登录。

已有库升级：停止旧容器后再启动新版本；单实例拥有 `/data`。入口先校验配置，再对已有正式库备份、迁移，全部成功后 `exec` 单 worker。新目录显式初始化正式空库。未知/demo/损坏数据库拒绝启动；迁移失败保留原库及已生成备份，禁止删除重建。health 只检查本地迁移就绪，不检查远端在线状态。不要同时对同一卷启动两个实例或在线执行 migrate。

## 外部服务与秘密

[基础 Compose](../compose.yaml) 只挂管理员密码哈希，无外部服务也可登录。[可选覆盖示例](../compose.providers.example.yaml) 提供 Bangumi/Emby/Agent 的文件 secrets：复制为被 Git 忽略的 `compose.providers.yaml`，仅保留实际配置的服务环境键、挂载和顶层 secret；不需要的部分一起移除。普通配置填写 [docker.env 模板](../config/docker.env.example)，秘密不进入环境值。

```bash
docker compose --env-file config/docker.env -f compose.yaml -f compose.providers.yaml config --quiet
docker compose --env-file config/docker.env -f compose.yaml -f compose.providers.yaml up -d --no-build --wait
```

`/run/secrets/*` 对应用只读。宿主文件 0600、目录 0700，并确保运行 UID 可读。轮换秘密后重新创建容器；不要在镜像构建中传入凭据。NAS 的显式出站代理、NO_PROXY、Emby 内部地址和独立浏览器模板沿用 [运维](07-operations.md)。未核实的浏览器模板留空；未配置 provider 不回退到 demo。

## 数据命令与恢复

在线备份使用 SQLite backup API；导入、恢复只写新文件。命令默认读 `/data/anitrace.sqlite3`，也可显式 `--database`。离线数据命令不加载认证配置或外部凭据。

```bash
docker compose --env-file config/docker.env exec -T anitrace \
  python -m app.cli export --output /data/export-new.json
docker compose --env-file config/docker.env exec -T anitrace \
  python -m app.cli backup --output /data/backup-new.sqlite3
# 备份和 backup-new.sqlite3.manifest.json 必须一起保存。
docker compose --env-file config/docker.env stop
# 以下 run 不启动后端，也不连接外部服务。
docker compose --env-file config/docker.env run --rm --no-deps anitrace \
  python -m app.cli import --input /data/export-new.json --database /data/imported-new.sqlite3 --dry-run
docker compose --env-file config/docker.env run --rm --no-deps anitrace \
  python -m app.cli import --input /data/export-new.json --database /data/imported-new.sqlite3
docker compose --env-file config/docker.env run --rm --no-deps anitrace \
  python -m app.cli restore --input /data/backup-new.sqlite3 --database /data/restored-new.sqlite3
```

恢复后仍需独立数据目录，并把新库命名为 `anitrace.sqlite3`，以 `ANITRACE_AUTO_SYNC=false` 启动核对，确认后才在授权窗口切换。不要覆盖现用唯一副本。JSON 不含认证/操作/观察；备份含私人数据库内容，恢复会撤销 session、清观察并阻止未同步写入；未决操作仅只读确认。跨数据库版本恢复先使用备份记录的兼容应用版本，再在副本中迁移，不自动 downgrade。

## 本地验收与镜像维护

```bash
# 使用独立临时目录、随机回环端口和合成凭据，无真实服务请求。
docker build -t anitrace:p4-local .
(cd backend && uv run --frozen ../scripts/verify_container.py)
```

脚本实测新目录启动、非 root/只读根、health、SPA/API 404、本机 TLS 反代 Secure cookie/Origin、重启持久化、一致性备份恢复、旧会话拒绝及迁移失败停止启动。临时数据保留在输出路径；默认停止并移除脚本自己的容器，不删除数据或用户实例。浏览器可选 `--keep-browser` 仅用于本机 development 合成账号，检查后按输出 project 名 `docker compose -p <project> -f compose.yaml down` 收尾（实际使用的配置参数见脚本）；不能部署该验收配置。

当前脚本可用 `--image-tag p5-local` 选择镜像；`--seed-json /absolute/path/to/synthetic-v2.json` 只接受有历史的合成 v2 资料，额外比较历史／作品／偏好在 API 导出、重启与隔离恢复后的语义。不要传真实私人导出。P5 使用实际页面生成的合成下载；`0004` 临时旧库的入口备份升级与 manifest 也在容器中实测。

镜像使用 Node/Python/uv 的版本及多架构索引 SHA-256，pnpm 和 uv 锁定安装；运行镜像只含 Python 运行依赖、当前源码、迁移、Schema 和静态产物。根目录只读，只有数据卷和受限 tmpfs 可写；drop ALL capabilities、no-new-privileges、init 信号转发、资源/PID/日志限制在 Compose 配置。静态 hash assets 可缓存，HTML 重新验证；API 与导出 no-store。构建上下文排除数据、secrets、历史、依赖和示范素材。

固定摘要后，`--pull` 不会自动升级到同标签的新摘要。维护时主动核实并更新基础镜像摘要与锁文件，重建、重跑验收后再发布；本轮没有 CI、镜像仓库发布或漏洞扫描结果。已核对依据：[Docker 构建建议](https://docs.docker.com/build/building/best-practices/)、[uv Docker 指南](https://docs.astral.sh/uv/guides/integration/docker/)、[Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/)。
