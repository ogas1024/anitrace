# 部署与数据恢复

本文是完整运维目标契约。2026-10-26 已实现 P0 配置加载、hash-password/init/migrate CLI、session/CSRF 与 Agent Bearer；实际命令见 [README](../README.md#启动本地正式入口)。导出/完整恢复/Docker/公网仍待 P4 与授权验收；示例均不得填入真实机密。

## 1. 部署形态

一个 Docker 镜像，构建阶段生成前端静态文件，运行阶段包含 Python 后端。单 worker；容器内部端口默认 8000。数据目录 `/data`，Compose 用 `./data:/data` 持久化，运行非 root。应用代码不能被挂载数据覆盖。

正式配置纳入 Homelab 的 `hosts/home/anitrace/`，预期 NAS 位置 `/vol1/1000/Dockers/anitrace`；这是建议位置，尚未创建。Caddy 沿用 `import home <port>`，域名和宿主机端口部署前确定。Caddy、DNS、NAS 都未在本次修改。

启动顺序：配置校验→备份旧库（升级时）→Alembic 迁移→启动后端。迁移失败不自动删除或重建旧库，应用保持未就绪。本地数据库迁移与必要本地初始化未完成时 health 返回 503；首次 Bangumi 同步不是 health 就绪条件，必须允许用户登录查看未连接状态；Bangumi/Emby 失联不应导致容器无限重启。

## 2. 配置契约

实现支持 `_FILE` 方式读取显式提供的秘密，不自动搜索凭据或加载 `.env`。下面是配置键名；本地正式运行模板见 [development.env.example](../config/development.env.example)，不含真实值。P0 读取并校验同步配置，自动同步任务由 P1/P3 接通后才启动。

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
| `ANITRACE_EMBY_BASE_URL` | NAS 内部 API 地址，明确是否含 `/emby` 前缀，适配器统一处理 |
| `ANITRACE_EMBY_WEB_URL` | 可选，用户浏览器可访问的 Emby Web 地址，与 API 地址分开；P3 核对实际版本的对象路由后生成深链，未配置则不显示 Emby 跳转 |
| `ANITRACE_EMBY_TOKEN_FILE` | 专用 Emby API key |
| `ANITRACE_EMBY_LIBRARY_IDS` | 可选库 ID 白名单 |
| `ANITRACE_AUTO_SYNC` | 默认 true；测试、恢复演练设 false |
| `ANITRACE_SYNC_INTERVAL_SECONDS` | 默认 900 |
| `ANITRACE_TRUSTED_PROXY_CIDRS` | 明确代理地址范围，默认空；不能无条件信任 `*` |

这些秘密由用户/部署渠道提供，不由执行模型去搜已有文件。示例文件只放占位或空值。配置切换后的账号/服务器身份校验见接入文档。

## 3. 公网登录

- 独立账号，无注册。通过本地管理 CLI 交互式生成密码哈希文件，禁止把明文密码放命令参数、历史或日志。没有初始化凭据时生产拒绝服务，不能暴露抢占式初始化页面。
- 使用维护中的 Argon2id 实现，不自写密码学。密码哈希通过文件提供；密码轮换后撤销所有现有会话。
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

机器契约为 [export-v1.schema.json](contracts/export-v1.schema.json)，示例为 [export-v1.example.json](contracts/export-v1.example.json)。格式版本与数据库版本独立。

包含：稳定 work UUID、Bangumi subject ID、可独立识别作品的缓存字段、收藏快照、当前来源（含原始标题与人工确认标签）、已确认绑定、偏好、Bangumi 数字账户身份（若已绑定）。包含已退出收藏但仍留在本地的 work。**不包含**凭据、密码哈希、session、操作日志、Emby 观察缓存、原始 API 响应。

2026-10-25 的未发布 v1 草案增补可选 source_title/tags：新导出完整写出，旧格式缺少时补 null/空标签。导入不访问 dmhy、不重新解析标题；保留人工修正，即使标签与标题不一致。具体字段见 [资源标签](11-resource-tags.md)。

导出在数据库一致性读事务中生成；应用 export schema 验证。虽然不含机密，收藏与来源仍是私人数据，不能提交到 Git 或上传公共站点。

待实现管理 CLI：`export --output <new-file>`、`import --input <file> --database <new-db> --dry-run`、`import --input <file> --database <new-db>`。实际入口名称由 P0 定义并写入 README，但参数语义固定。

导入规则：

1. 默认文件上限 20 MiB，先检查格式版本、JSON Schema（含 format checker）、UUID/外部 ID 唯一性、绑定引用、状态一致性和集范围。来源字段复用 API 的 URL 验证规则，不能仅依靠 JSON Schema 的 URI 格式检查。
2. `dry-run` 只读，汇报可导入数量与错误，不改数据库或文件。
3. 目标必须是不存在的新数据库；拒绝覆盖或与在线应用共享。一次事务导入，失败不留下可误用的半成品；保留错误证据而不是覆盖用户文件。
4. 导入收藏是历史快照，不是待推送指令。导入后 UI 标记待同步；所有媒体观察从 unknown 开始。
5. 保留绑定的服务器 ID 和来源信息；新连接不同账号/服务器时阻止混用，提示另行迁移。不得仅因为标题相同就合并 work。
6. 不恢复登录会话，也不自动登录；不发出任何外部写请求。下一次在线同步只会读取 Bangumi 并更新快照。

## 5. 数据库备份与恢复

原样恢复使用 SQLite 一致性备份 API，或在应用完全停止并完成正确 checkpoint 后备份；禁止只复制活跃 WAL 数据库的 `.sqlite` 主文件就宣称完整。[Python 官方 backup API](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup)

待实现 CLI：`backup --output <new-file>`，输出一致性快照、数据库迁移版本与校验摘要，不输出内容。哈希只检查传输完整性，不能代替恢复演练。备份可能包含 session 和操作状态，按私人数据保护；机器秘密文件另由部署渠道备份，不装入 JSON 导出。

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

以下是功能交付后的操作顺序，不表示当前版本均已实现。当前可用命令看项目 README，完成与验证范围看 STATUS；执行模型在对应阶段完成后补充实测命令，不提前编造可执行部署手册。

1. 在本地完成数据库迁移和管理员初始化，确认登录、退出与数据目录持久化。
2. 由用户通过约定渠道配置 Bangumi token 和 UA；检查返回的账号身份，再完成首次完整只读同步。未建立同步基线前不能修改收藏。
3. 配置 Emby 服务器、只读访问凭据与库范围；用少量已知条目核对电影/季候选，确认关联后检查资源存在状态。
4. 需要 Agent 时再配置独立 token，先验证查询与 OpenAPI；不得把查询成功当成真实收藏写入已获授权。
5. 完成一次导出与独立目录恢复演练，再按已授权部署任务接入 NAS/Caddy；记录实际域名、镜像版本、端口和备份位置。

| 现象 | 排查与处理 |
|---|---|
| AniTrace API 返回 401 | 区分浏览器会话失效与 Agent token 无效；重新登录或通过部署渠道检查配置，不输出凭据 |
| 返回 AUTH_METHOD_CONFLICT | 请求同时带了会话 Cookie 和 Bearer；调用方只保留一种认证方式 |
| Bangumi 认证或账号身份检查失败 | 在集成状态中确认失败类别；更新配置后重新做身份检查和只读同步，不清空本地记录 |
| 收藏修改结果 uncertain | 查看操作状态并只读同步确认；不要重复点击或换幂等键强行重发 |
| Emby 显示 unknown/stale | 检查 Emby 可达性、凭据、库范围和最近成功扫描时间；完整刷新后再判断，不能据此删来源或关联 |
| 入库状态或匹配对象不对 | 先核对 Emby 实际电影/季及集范围，再修正关联；“存在”不保证整季齐全或资源版本满意 |
| 升级或迁移失败 | 保留当前文件与错误信息；按上一节在独立目录恢复兼容版本，不覆盖唯一数据副本 |

尚待实际交付补充：运行版本生成的 OpenAPI、生产部署参数与实测命令、真实服务联调和恢复记录。未来 115 自动化链路的详细操作约定在实际接入时再写，不阻塞当前应用。
