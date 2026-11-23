# 部署与数据恢复

本文定义配置、部署和恢复契约；实际启用范围及最近发布证据见 [STATUS](../STATUS.md)。本地命令见 [本地运行](local-development.md)，容器步骤见 [运行手册](containers.md)。示例不含真实机密，也不自动授权更改运行服务。

## 1. 部署形态

一个 Docker 镜像，构建阶段生成前端静态文件，运行阶段包含 Python 后端。单 worker；容器内部端口默认 8000。数据目录 `/data`，Compose 用 `./data:/data` 持久化，运行非 root。应用代码不能被挂载数据覆盖。

正式部署配置由 Homelab 的 `hosts/home/anitrace/` 管理；首次部署位置和网络证据见 [首发快照](../../deploy/p5/README.md)。下一次升级先核对该仓库及实际主机，不把旧记录或示例当作当前配置。

启动顺序：配置校验→备份旧库（升级时）→Alembic 迁移→启动后端。迁移失败不自动删除或重建旧库，应用保持未就绪。本地数据库迁移与必要本地初始化未完成时 health 返回 503；首次 Bangumi 同步不是 health 就绪条件，必须允许用户登录查看未连接状态；Bangumi/Emby 失联不应导致容器无限重启。

## 2. 配置契约

实现支持 `_FILE` 方式读取显式提供的秘密，不自动搜索凭据或加载 `.env`。下面是配置键名；本地正式运行模板见 [development.env.example](../../config/development.env.example)，不含真实值。P0 读取并校验同步配置，P1 已接通 Bangumi 自动同步；P3 已接通 Emby 已绑定目标的只读观察。

| 配置 | 含义/默认 |
|---|---|
| `ANITRACE_PUBLIC_ORIGIN` | 唯一外部 Origin，例如部署时选定的 HTTPS 域名；生产必填 |
| `ANITRACE_ENV` | production/development；仅显式 development 可用本地 HTTP cookie |
| `ANITRACE_DATA_DIR` | `/data` |
| `ANITRACE_ADMIN_USERNAME` | 本地单用户名称 |
| `ANITRACE_ADMIN_PASSWORD_HASH_FILE` | Argon2id 密码哈希文件，服务启动读取；不使用明文环境变量密码 |
| `ANITRACE_AGENT_TOKEN_FILE` | 可选，独立的高熵 AniTrace Agent token 文件；启动读取，缺省关闭 Bearer 访问；轮换后重启使旧值失效 |
| `ANITRACE_BANGUMI_TOKEN_FILE` | 用户从官方入口提供的个人 Access Token；未配置时只显示连接提示；到期/撤销后手工更新，不假设存在 refresh token |
| `ANITRACE_BANGUMI_USER_AGENT` | 开发者个人标识＋应用名；分发时加版本号，开源时加真实项目主页；私有项目不要求主页，不使用库默认 UA |
| `ANITRACE_BANGUMI_USE_ENV_PROXY` | 默认 false；true 时仅 Bangumi 客户端使用 HTTPX 标准代理环境变量；不开启则忽略代理环境 |
| `HTTPS_PROXY` / `HTTP_PROXY` / `ALL_PROXY` / `NO_PROXY` | 配合上述开关；HTTPS API 通常使用 `HTTPS_PROXY=http://代理主机:端口`，NO_PROXY 为绕过名单 |
| `ANITRACE_EMBY_BASE_URL` | NAS 内部 API 地址，明确是否含 `/emby` 前缀，适配器统一处理 |
| `ANITRACE_EMBY_WEB_URL` | 可选，用户核对过的浏览器对象链接模板，必须含 `{item_id}` 与 `{server_id}` 才生成深链；普通地址仅保留配置，不自动猜路径。见下节 |
| `ANITRACE_EMBY_TOKEN_FILE` | 专用 Emby API key |
| `ANITRACE_EMBY_LIBRARY_IDS` | 可选库 ID 白名单 |
| `ANITRACE_AUTO_SYNC` | 默认 true；测试、恢复演练设 false |
| `ANITRACE_SYNC_INTERVAL_SECONDS` | 默认 900 |
| `ANITRACE_TRUSTED_PROXY_CIDRS` | 明确代理地址范围，默认空；不能无条件信任 `*` |

这些秘密由用户/部署渠道提供，不由执行模型去搜已有文件。示例文件只放占位或空值。配置切换后的账号/服务器身份校验见接入文档。

正式 Emby 已于 2026-10-28 接入，配置由 Homelab 独立分支维护，指定服务器、`ogas` 和 3 个库，通知开关保持关闭。面向用户的关联／导入／通知手动步骤见[Emby 使用指南](emby.md)，本轮证据见[正式配置验收](../reviews/emby-production-config-2026-10-28.md)。

### Emby 浏览器对象链接

P3 不从内部 API 地址推导对象页。先在实际 Emby Web 中打开一部电影和一个具体季，确认服务器、对象与当前版本路由，再把地址中的两项 ID 替换成 `{server_id}`、`{item_id}`，作为 `ANITRACE_EMBY_WEB_URL`。例如下面是 **fake 验收用模板**，不是实际部署路由的保证：

```text
https://media.example/web/index.html#!/item?id={item_id}&serverId={server_id}
```

模板不得含用户名、密码、API key 或 token。AniTrace 仅替换和编码这两个标识；不请求模板、不启动播放。未配置、仅配置普通地址、目标未关联、身份/凭据/库范围变化、检查失败或过期时不生成 Emby 对象跳转。多绑定仅为各自新鲜 present 的目标生成链接，不因另一个目标存在就全部可跳转。真实版本尚未核对时留空即可。

### 本地配置与凭据存放

本地采用三个层次：

| 文件 | 内容 | Git |
|---|---|---|
| `config/development.env.example` | 配置格式、非真实地址示例、占位符 | 提交 |
| `config/development.env` | 本机端口、代理、开发者 UA、秘密文件路径；从 backend 目录显式 source | 忽略 |
| `secrets/bangumi-access-token`、`secrets/emby-api-key` | 各文件只有一项真实凭据，允许结尾换行；不是 KEY=value | 整个 secrets 目录忽略 |

秘密目录权限 0700、秘密文件 0600。首次使用从模板复制本机配置，之后保留它，不每次从模板覆盖。模板不是自动加载入口，也不是全部配置都经过真实服务验证的证明。2026-10-26 用户提供的根目录 `.env` 已经无回显地拆分到两个文件；原文保存在 `secrets/legacy-env-*.backup`，当前根 `.env` 只有说明注释。后续请更新专用秘密文件，不再往根 `.env` 放明文凭据。

从 `backend/` 运行时，主要配置是：

```bash
ANITRACE_BANGUMI_TOKEN_FILE=../secrets/bangumi-access-token
ANITRACE_BANGUMI_USER_AGENT='your-developer-identity/AniTrace/0.1.0'
# 用户已提供 NAS/Emby 地址；本机已配置，尚未做连通性或 P3 验收：
ANITRACE_EMBY_BASE_URL=http://10.1.1.10:8096
ANITRACE_EMBY_TOKEN_FILE=../secrets/emby-api-key
```

在「设置 → 服务连接」展开对应服务，填写 Bangumi 访问令牌，或同时填写 Emby API 地址和新 Key，点击「验证并保存」。后端读取 Bangumi 账号或 Emby 服务器和媒体库权限，已有资料绑定不同身份时拒绝保存。服务正在处理其他请求时可稍后重试。成功后立即启用；首次完整同步或更换凭据后的刷新另有结果。已有收藏、绑定及观看经历保留。Emby 连接改变后检查观看采集开关。

页面配置优先于部署提供的令牌与 Emby API 地址。持久数据目录内的 `bangumi.json`、`emby.json` 含可用令牌，按部署秘密备份（0600），业务 JSON 导出和 SQLite 快照均不含这些文件。需要退回部署配置时，停应用，在该目录执行 `mv -i bangumi.json bangumi.json.saved` 或 `mv -i emby.json emby.json.saved`，确认原部署凭据可用并重启。需要更换账号或服务器时使用独立数据目录并保留原目录。开发者 UA、媒体库范围、观看用户与通知配置仍可由部署指定。

地址和 Emby key 已配置不等于 Emby 已连接；P3 provider 已用 fake HTTP 验证，后续追加的[单条目真实只读链路](../reviews/p3-real-readonly-2026-10-26.md)也已通过，浏览器对象路由仍未核对。AniTrace 本地管理员密码仍通过 `uv run --frozen python -m app.cli hash-password --output data/production/admin-password-hash` 交互式初始化，不与 Bangumi token 混用，不在聊天中传递密码。

### Bangumi 令牌过期与换新

本次用户生成的个人 Access Token 选择了 **365 天**有效期。这是本次凭据的选项，不是程序保证的统一有效期。以官方页面实际到期时间为准；目前不存储到期日、不基于配置时间猜测到期、不自动续期。

过期、撤销或无效 token 通常使上游返回 401；权限不足可能返回 403。AniTrace 统一转换为 **HTTP 503 + `PROVIDER_AUTH_FAILED`**，消息为“Bangumi 令牌无效、已过期或权限不足，请更新凭据后刷新收藏。”设置页显示连接异常，同步操作含该错误。不能单凭此错误断言一定已经到期；先核对有效期、复制是否完整以及授权。它不会撤销本地登录、清空收藏缓存，自动外部任务会暂停；不降级匿名、不套用 OAuth refresh token。

换新步骤：

1. 登录同一个 Bangumi 账号，在[官方个人令牌入口](https://next.bgm.tv/demo/access-token)重新生成 Access Token。该入口由[官方 API 仓库](https://github.com/bangumi/api/blob/master/open-api/api.yml)列出；当前场景不需注册第三方 OAuth 应用。
2. 在本机将项目 `secrets/bangumi-access-token` 的全部内容替换为新 token（只有 token 本身，无变量名或引号），保持 0600；`config/development.env` 中的 `_FILE` 路径通常不需要改。不要提交或发到聊天。
3. 重启正式后端，使它重新读取文件；仅修改文件不会让正在运行的进程自动换 token。换新后保留旧收藏，但连接显示 SYNC_REQUIRED，先在设置“刷新 Bangumi 收藏”。
4. 身份一致且完整只读同步成功后才恢复收藏写入。若返回 IDENTITY_CHANGED，说明新 token 指向另一账号，应停止检查配置，不把两个账号合并。
5. Docker 部署时更新 Compose secret 对应的宿主机凭据文件，并重新创建服务，使文件重新挂载且进程重读。容器配置用 `ANITRACE_BANGUMI_TOKEN_FILE=/run/secrets/bangumi_access_token`；运行步骤已在 P4 用合成凭据验证，不代表真实 NAS 已部署。

### 出站代理与 NAS 网络

**本机调试使用 Mihomo TUN，不再配置额外的应用层代理。** 当前 `config/development.env` 设置为：

```bash
ANITRACE_BANGUMI_USE_ENV_PROXY=false
```

本机 HTTP_PROXY/HTTPS_PROXY/ALL_PROXY 示例保持注释。false 只表示 Bangumi HTTPX 不使用环境代理，不代表流量绕过操作系统的 TUN 路由；不要把它写成“已验证直连”。本轮没有更改 Mihomo/TUN 配置，也没有为这个配置更正重新发送真实账户请求。

**将来在 NAS Docker 实际部署时再启用显式代理**，环境值与本机配置分开。根据 [HTTPX 官方环境变量说明](https://www.python-httpx.org/environment_variables/)和[代理说明](https://www.python-httpx.org/advanced/proxies/)，候选容器配置为：

```bash
ANITRACE_BANGUMI_USE_ENV_PROXY=true
HTTPS_PROXY=http://10.1.1.20:7890
HTTP_PROXY=http://10.1.1.20:7890
NO_PROXY=localhost,127.0.0.1,::1,10.1.1.10,emby
```

HTTPS 目标通常仍通过 `http://` HTTP CONNECT 代理；代理 URL 协议不是目标站点协议。该开关只应用于 Bangumi provider；没有把来源抓取或 Emby 客户端改成全局代理，也不关闭 TLS 验证、不跟随重定向、不把 token 放到代理 URL。启用 HTTPX 环境配置时也会接受它支持的证书环境配置；不要设置不可信的 SSL_CERT_FILE/SSL_CERT_DIR。当前没有安装 SOCKS 依赖，示例使用 HTTP 代理。

用户确认 NAS 为 `10.1.1.10`，Emby API 地址为 `http://10.1.1.10:8096`；代理主机是另一个地址 `10.1.1.20:7890`。本机当前使用 TUN，不显式使用 `127.0.0.1:7890`。未来 NAS 容器需用可从容器访问的局域网代理，例如 `HTTPS_PROXY=http://10.1.1.20:7890`；要求代理允许来自 NAS 的局域网连接、主机在线且防火墙允许。当前没有更改代理软件、监听或防火墙，也没有验证 NAS 到该代理的链路。容器中的 127.0.0.1 指容器本身，不能直接复用 Mac 本机地址。

Emby 同在 NAS 时，地址选择取决于部署网络：

- `http://emby:8096`：AniTrace 与 Emby 加入同一个自定义 Docker 网络，并且 `emby` 是有效服务名或网络别名时可用；同 NAS 本身不保证此名称能解析。
- `http://127.0.0.1:8096`：NAS 主机进程或采用 host 网络的 AniTrace 才可能指向 NAS 主机上的 Emby；普通桥接容器里指向自身。
- `http://10.1.1.10:8096`：用户已确认的 NAS/Emby 地址；Emby 端口已发布且允许访问时，可供桥接容器或 Mac 使用，部署时仍需验证连通性。不要与代理主机 `10.1.1.20` 混淆。

将内部 Emby 主机名/IP 加入 NO_PROXY 方便后续采用标准代理环境的工具；AniTrace 当前只为 Bangumi 启用该开关。`ANITRACE_TRUSTED_PROXY_CIDRS` 则用于入站 Caddy/XFF，与出站 HTTP 代理无关。

Docker 阶段按 [Compose secrets 官方约定](https://docs.docker.com/compose/how-tos/use-secrets/)把秘密以文件挂到 `/run/secrets/`，环境只放路径与普通配置。不能在 Dockerfile、镜像层或 Compose environment 中内嵌真实 token。正式镜像/Compose 已提供并在本机验证；真实秘密部署和 NAS 连通性仍未验收。

## 3. 公网登录

- 独立账号，无注册。通过本地管理 CLI 交互式生成密码哈希文件，禁止把明文密码放命令参数、历史或日志。没有初始化凭据时生产拒绝服务，不能暴露抢占式初始化页面。
- 使用维护中的 Argon2id 实现，不自写密码学。首次登录使用部署配置。登录后在「设置 → 本地账号 → 修改用户名或密码」输入当前密码，可单独改名、改密或同时修改。成功后所有设备重新登录。设置使用数据目录内的 `account.json`（0600，仅用户名及 Argon2id 哈希），优先于部署凭据，需随私有配置备份。遗忘密码时先停服务，在挂载的持久数据目录执行 `mv -i account.json account.json.saved`，确认部署用户名／密码哈希可用后重启，以部署凭据登录并重新设置。数据库和观看资料无需恢复。
- session 使用不可预测随机值，数据库只存其哈希；cookie 为 HttpOnly、Secure、SameSite=Lax、Path=/，不设置宽泛 Domain。默认绝对有效期 7 天，退出立即失效。
- cookie 名为 `anitrace_session`，CSRF 请求头为 `X-CSRF-Token`。`GET /auth/session` 返回当前 session 对应的 CSRF 值，前端只放内存；写请求缺失或不匹配返回 403。只对 AniTrace 的 session cookie 与 Bearer 同时出现判混合认证，其他无关 cookie 不参与判断。
- session CSRF token＋严格 Origin 检查保护写接口；登录也拒绝不可信 Origin。生产不开放任意 CORS。
- 登录默认每账号与来源 IP 各 5 次/分钟，超限 429；只从明确信任的反代读取真实客户端 IP。日志不记录密码、cookie、认证头。
- FastAPI 交互文档页面生产可关闭；`/api/v1/openapi.json` 必须保留并要求 session 或 Agent Bearer 认证，供脚本读取。只公开不带配置的 health；所有私有业务响应和导出 `Cache-Control: no-store`。
- Agent token 具有本人的业务 API 权限，使用独立只读秘密文件、恒定时间比较和日志脱敏，不增加 token 数据表或细分权限系统。Bearer 分支不要求浏览器 CSRF，但混用 cookie 与 Bearer 必须拒绝；本地 session 仍完整检查 CSRF/Origin。token 不进入 JSON 导出。
- P0 的 CLI 为 `python -m app.cli hash-password --output <new-file>`、`init`、`migrate`。哈希文件权限 0600，交互输入 12–1024 字符密码，不回显、不覆盖；正式初始化只创建独立空库。migrate 要求先停应用，升级前一致性备份；原示范旧库仅可沿 init-demo 升级，不能转换为生产库。启动与 health 不自动迁移。
- 运行 Uvicorn 使用 `--no-proxy-headers`，保留真实直接对端；应用只接受 `ANITRACE_TRUSTED_PROXY_CIDRS` 内对端提供的 XFF 链，从右向左找首个不可信地址。默认空时忽略代理头，单账号与每来源 IP 各 5 次/60 秒，限流为本进程内状态，要求单 worker。
- 外链只允许 http/https，使用 `noopener noreferrer`；简介/备注作为文本显示，不直接渲染外部 HTML。海报第一版使用已验证的 HTTPS 图片地址和 no-referrer，不实现任意 URL 的图片代理。

## 4. JSON 导出与迁移

机器契约为 [export-v1.schema.json](../contracts/export-v1.schema.json)，示例为 [export-v1.example.json](../contracts/export-v1.example.json)。格式版本与数据库版本独立。

包含：稳定 work UUID、Bangumi subject ID、可独立识别作品的缓存字段、收藏快照、当前来源（含原始标题与人工确认标签）、已确认绑定、偏好、Bangumi 数字账户身份（若已绑定）。包含已退出收藏但仍留在本地的 work。**不包含**凭据、密码哈希、session、操作日志、Emby 观察缓存、原始 API 响应。

2026-10-25 的未发布 v1 草案增补可选 source_title/tags：新导出完整写出，旧格式缺少时补 null/空标签。缺失的元数据检查时间以 1970 年过期标记存储，来源更新时间为空时记录本次导入时间；这些运维时间可不同，用户字段不变。导入不访问 dmhy、不重新解析标题；保留人工修正，即使标签与标题不一致。具体字段见 [资源标签](../reference/resource-tags.md)。

导出在数据库一致性读事务中生成；应用 export schema 验证。虽然不含机密，收藏与来源仍是私人数据，不能提交到 Git 或上传公共站点。

已实现离线管理 CLI：`export --output <new-file>`、`import --input <file> --database <new-db> --dry-run`、`import --input <file> --database <new-db>`。入口均为 `python -m app.cli`，见 README；导出可显式 `--database`，缺省只用 ANITRACE_DATA_DIR 定位，不加载服务凭据。

导入规则：

1. 默认文件上限 20 MiB，先检查格式版本、JSON Schema（含 format checker）、UUID/外部 ID 唯一性、绑定引用、状态一致性和集范围。来源字段复用 API 的 URL 验证规则，不能仅依靠 JSON Schema 的 URI 格式检查。
2. `dry-run` 只读，汇报可导入数量与错误，不改数据库或文件。
3. 目标必须是不存在的新数据库；拒绝覆盖或与在线应用共享。一次事务导入，失败不留下可误用的半成品；保留错误证据而不是覆盖用户文件。
4. 导入收藏是历史快照，不是待推送指令。导入后 UI 标记待同步；所有媒体观察从 unknown 开始。
5. 保留绑定的服务器 ID 和来源信息；新连接不同账号/服务器时阻止混用，提示另行迁移。不得仅因为标题相同就合并 work。
6. 不恢复登录会话，也不自动登录；不发出任何外部写请求。下一次在线同步只会读取 Bangumi 并更新快照。

## 5. 数据库备份与恢复

原样恢复使用 SQLite 一致性备份 API，或在应用完全停止并完成正确 checkpoint 后备份；禁止只复制活跃 WAL 数据库的 `.sqlite` 主文件就宣称完整。[Python 官方 backup API](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup)

已实现 CLI：`backup --output <new-file>`，输出一致性快照及同名 `.manifest.json`，记录应用版本、迁移版本与 SHA-256；不输出内容。恢复为 `restore --input <backup> --database <new-db>`，校验清单后只创建新库。哈希只检查传输完整性，不能代替恢复演练。备份可能包含 session 和操作状态，按私人数据保护；机器秘密文件另由部署渠道备份，不装入 JSON 导出。

恢复流程：

1. 将当前数据和应用版本留作可恢复备份，不覆盖唯一副本。
2. 在独立目录用兼容应用版本恢复，关闭自动同步；做 SQLite integrity_check 和迁移版本检查。
3. 撤销 session；未完成写操作设 uncertain，绝不重新发送。配置对应账号后才能做只读确认。
4. 核对收藏数量、来源文本、绑定与偏好，重新登录，再做只读联通检查。
5. 确认无误后，在已授权维护窗口切换数据目录；失败回到原目录和版本，不尝试不受支持的自动降级迁移。

Homelab 现有备份系统最终应收集一致性快照；新增周期任务按 Homelab 的 systemd/文档规范纳管。本次不创建定时任务。

## 6. 部署前才需要的信息

域名、未占用宿主机端口、密钥文件的部署渠道、实际 Bangumi 身份、Emby 服务器与库范围、Caddy 实际来源地址、备份接入位置。这些不阻塞本地开发，不能自行猜成已确定值。

授权部署后依 Homelab 生命周期规则同步服务 README、services、schedule、migration、changelog 等，执行其 doc-check；公网验证从实际外部路径进行，不只依赖 Mac 的端口探测。

## 7. 首次配置与常见问题

以下功能在 P4 已完成本地实现和临时数据验收；真实部署按授权范围执行。当前可用命令看项目 README，完成与验证范围看 STATUS；执行模型在对应阶段完成后补充实测命令，不提前编造可执行部署手册。

1. 在本地完成数据库迁移和管理员初始化，确认登录、退出与数据目录持久化。
2. 由用户通过约定渠道配置 Bangumi token 和 UA；检查返回的账号身份，再完成首次完整只读同步。未建立同步基线前不能修改收藏。
3. 配置 Emby 服务器、只读访问凭据与库范围；用少量已知条目核对电影/季候选，确认关联后检查资源存在状态。
4. 需要 Agent 时再配置独立 token，先验证查询与 OpenAPI；不得把查询成功当成真实收藏写入已获授权。
5. 完成一次导出与独立目录恢复演练，再按已授权部署任务接入 NAS/Caddy；记录实际域名、镜像版本、端口和备份位置。

| 现象 | 排查与处理 |
|---|---|
| AniTrace API 返回 401 | 区分浏览器会话失效与 Agent token 无效；重新登录或通过部署渠道检查配置，不输出凭据 |
| 返回 AUTH_METHOD_CONFLICT | 请求同时带了会话 Cookie 和 Bearer；调用方只保留一种认证方式 |
| PROVIDER_AUTH_FAILED（HTTP 503） | 令牌无效/过期/权限不足；按本页“Bangumi 令牌过期与换新”更新秘密文件并重启，完成只读同步；不撤销本地登录 |
| UPSTREAM_UNAVAILABLE（HTTP 502/503） | 先排查代理、DNS、网络与 TLS，不据此认定令牌到期；不关闭证书验证 |
| Bangumi 认证或账号身份检查失败 | 在集成状态中确认失败类别；更新配置后重新做身份检查和只读同步，不清空本地记录 |
| 收藏修改结果 uncertain | 查看操作状态并只读同步确认；不要重复点击或换幂等键强行重发 |
| Emby 显示 unknown/stale | 检查 Emby 可达性、凭据、库范围和最近成功扫描时间；完整刷新后再判断，不能据此删来源或关联 |
| 入库状态或匹配对象不对 | 先核对 Emby 实际电影/季及集范围，再修正关联；“存在”不保证整季齐全或资源版本满意 |
| 升级或迁移失败 | 保留当前文件与错误信息；按上一节在独立目录恢复兼容版本，不覆盖唯一数据副本 |

尚待实际交付补充：运行版本生成的 OpenAPI、生产部署参数与实测命令、真实服务联调和恢复记录。未来 115 自动化链路的详细操作约定在实际接入时再写，不阻塞当前应用。

## 8. 观看记录的配置与迁移目标（分阶段实现）

[观看记录阶段](../product/watching-history.md) 需增加独立 Emby 用户选择、自动记录与 Bangumi 集写回开关、入站通知认证、范围／限额和最近接收状态。H05 已实现服务端配置、页面独立开关与来源认证，参数名和示例见下文 H05 小节；Compose／部署渠道须显式传入这些可选参数，本轮未配置真实接收端。它不作为核心前置；秘密仍由服务端文件提供，不写 URL 或浏览器。

默认未配置即关闭通知与自动写回。正式启用时明确所选服务器／用户、媒体库和写回范围；用户认可自动入账的产品行为不等于本轮可配置真实 Emby 或测试真实 Bangumi 写入。真实部署须另行授权、读取 Homelab AGENTS，并验证可访问的服务端接入；不要求用户组织三个播放器的完整测试。核心页面可先独立交付，辅助兼容性随可取得的实际使用证据改进。事件来源身份变化先停用旧采集关系，不能混入新账户。

### 新导出版本

H01 已交付 **export v2** [Schema](../contracts/export-v2.schema.json)／[示例](../contracts/export-v2.example.json)／校验与 v1→v2 导入器，v1 Schema 保持原样。数据格式版本与 REST `/api/v1`、数据库 migration 编号分别管理。

v2 除现有业务字段，还需保留：历史基线、轮次／结束结果、记录与时间精度／时区、人工续看锚点、已确认章节关系、人工修正、撤销标记及最小去重／抑制依据。来源身份只保存必要的服务器／用户／事件关联，不包含秘密、完整原始通知、媒体路径／URL、登录会话或远端写队列。高频播放进度暂存和当前外部状态缓存不作为可移植历史；记录必须脱离这些缓存仍可解释。

- 新版本读取旧 v1 时保留原 work／来源／绑定／偏好及身份；新增历史默认空，不在格式迁移中猜测观看时间或次数。用户再显式执行历史基线导入。
- 从含历史的新库导出只能默认生成完整 v2，不静默降级 v1 丢历史。旧程序明确拒绝未知版本；不能把 v2 字段塞入 v1 或改写原 v1 示例制造通过。
- 新旧库副本迁移均先备份；验证 ID 关联、粗日期、已取消收藏的历史、撤销抑制、跨轮重复观看、映射变更前后语义和一次完成不重复累计。
- JSON 往返与 SQLite 隔离恢复后重放同一合成事件／重新导入相同来源，不能重复入账或复活撤销项。会话仍撤销，通知接收和自动写回在恢复核对前关闭；新秘密在部署渠道重新配置。
- 恢复／导入零远端写入；未决状态／章节／组合操作只读确认。恢复旧代码不能直接打开已升级新库，使用匹配备份与应用版本，避免丢历史。

每个新增持久化闭环同时更新导出／恢复检查。H01 已验证 1000 部作品／10000 条记录及创建去重身份的紧凑 JSON 小于 20 MiB；输入和输出超限明确拒绝，HTTP 导出返回 413 EXPORT_TOO_LARGE，CLI 提示使用 SQLite 备份。资源编辑时间为 null 时保留未知，不能填成导入时刻。恢复前后零上游写，证据见[H01 自审](../reviews/h01-history-foundation-2026-10-27.md)。


### H02 观看意图与恢复（2026-10-27）

H02 当时迁移为 `0006_watching_actions`；当前 head 见下节。升级必须先停服务并执行带 SQLite backup 的 migrate；本轮只升级临时副本，现用库未动。v2 增加 history.intents，保留创建键、规范化意图、草稿／事实关联及分项结果；旧 H01 v2 缺此字段时读取为空，v1 仍仅做格式转换。它不是外部写队列：JSON 导入将未决意图恢复成 uncertain，启动、GET operation、导入与 SQLite 恢复均不发送写入；显式同步／确认只读核实。

SQLite 恢复清除章节快照，保留最小章节身份、历史、创建去重与未决意图；JSON 不导出章节状态缓存。章节写入意外改变五态会持久停用路径，后台同步不清除此锁；SQLite 备份保留，JSON 从 EPISODE_SIDE_EFFECT 意图重建。没有自动解锁或纠正五态；需后续核实协议和副作用后另行修复，不影响本地历史与普通条目状态。含观看意图的库拒绝降回 0005，使用匹配版本及升级前备份恢复，避免丢弃历史。

### H04 基线导入与恢复（2026-10-27）

H04 当时 head 为 `0007_history_imports`；当前为下节 H05 的 `0008_emby_watching`。运行中的旧库须停服务，按既有 `migrate` 先备份再升级；本轮仅验合成临时库，现用正式／demo 未升级。新增表见[数据约定](../reference/architecture.md#h04-基线导入持久化)。

v2 新增可选 `history.imports`、`history.import_identities`、`history.import_requests`，旧 v1／H01–H03 v2 缺失时为空，不创建基线。保留已应用导入的结果、账户／作品抑制与原请求回执；重复导入不能覆盖人工日期或复活撤销记录。未应用预览不导出，SQLite 恢复清除所有预览并要求重新完成身份一致的收藏同步。已成功的原键／原 preview_id 回执仍优先读取，恢复零外部写。含已应用导入的库拒绝降回 0006，使用匹配应用与升级前备份恢复。

## H05 可选观看联动配置（2026-10-28）

在已有 Emby API 配置上，显式提供 `ANITRACE_EMBY_WATCH_SERVER_ID` 与 `ANITRACE_EMBY_WATCH_USER_ID`。接收通知还需独立 `ANITRACE_EMBY_WEBHOOK_SECRET_FILE`；示例见 [development.env.example](../../config/development.env.example)。不在浏览器输入或回显机密，不自动寻找现有凭据。准确接收适配契约、鉴权、开关和真实未联调限制见 [Emby 观看](../reference/emby-watching.md)。

迁移 head 为 `0008_emby_watching`；升级前停应用并运行已有带备份 migrate 流程。只升级临时测试库，现用实例本轮未升级。恢复 JSON／SQLite 后采集开关关闭，未应用预览清除，来源证据、回执与抑制保留；重新核对配置、映射和用户后明确开启。真实服务器是否支持自定义安全 header、实际发送字段、代理注入及网络开放均须另行验证和授权，本文不是修改 Emby／NAS／Homelab 或部署的授权。
