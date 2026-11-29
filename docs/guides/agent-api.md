# Agent REST API 与媒体栈协作

## 1. 定位与范围

用户希望以后由 AI Agent 完成收集资源→整理→生成 STRM→Emby 入库。AniTrace 提供普通的、需要认证的 REST API，作为这条链路里的收藏与资源记录节点。Web 与 Agent 使用同一套业务接口，不让 Agent 操作网页或直接改数据库。

**本文描述第一版目标契约，已实现范围以 STATUS 为准。当前本地示范的演示 header 不是 Agent Bearer 认证。**

第一版只需要：

- HTTPS + JSON REST API。
- 一个独立的 AniTrace Agent Bearer Token。
- 按 Bangumi ID 找条目，以及现有的收藏、来源、媒体关联、同步查询接口。
- FastAPI 自动生成的 OpenAPI 和几段调用示例。

不做细分 scopes、多 token 管理平台、能力发现接口、MCP、通用 Webhook 平台、事件总线、全链路任务引擎或额外审计系统。现有同步 Operation 继续使用，不另建一套 Agent 任务系统。

## 2. 各自负责什么

| 组件 | 负责的事 |
|---|---|
| AniTrace | 查看收藏、记录当前资源来源、保存作品与 Emby 的关联、查询入库情况；显式请求时修改 Bangumi 状态 |
| 外部 Agent | 调用各工具完成收集链条，判断资源版本是否合适，处理失败，并把结果写回 AniTrace |
| 115 / 115lite | 存储、整理、生成 STRM；外部 Agent 已接入 115-lite-Web MCP，仅握手、工具发现与一项只读查询验证通过，写入/STRM 能力未验收 |
| Emby | 建库与扫描；AniTrace 第一版仅查询，扫描可由 Agent 通过其他已授权工具发起 |

这些工具由 Agent 串起来即可，不需要 AniTrace 包办整个流程。收集成功不能自动视为“看过”，生成 STRM 也不能直接视为 Emby 已入库。

2026-10-26，用户提供的 NAS 115-lite-Web 已配置到本机 Codex 的外部 MCP `115-lite-web`，不是 AniTrace 自身提供 MCP，也未接入应用 provider。连接验证发现 52 个工具；未执行重命名、移动、下载、删除或分享。访问凭据只在本机私有配置中保存，不进入项目。复杂资源整理与维护 Skill 仍是[后续待办](../archive/mvp-tasks.md#后续待办复杂资源整理与维护-skill)，等待用户提供典例；不能按 TMDB 全量清单自动认定用户缺集。

## 3. 简单认证

Agent 请求使用 `Authorization: Bearer <ANITRACE_AGENT_TOKEN>`。这是 AniTrace 自己的凭据，与 Bangumi/Emby token 分开。服务端通过 `ANITRACE_AGENT_TOKEN_FILE` 读取一个高熵随机 token，缺省不启用机器访问；只读秘密文件，不建 token 管理表。

token 等同本人的业务 API 权限，包含写收藏与导出，应只交给自己的受信任 Agent；它不授予 115、Emby 写操作或任意命令执行能力。使用恒定时间比较，不记录 token，不放 URL、前端或导出。轮换文件并重启应用使旧 token 失效。

浏览器继续用 session cookie + CSRF/Origin。Bearer 请求不要求浏览器 CSRF；同时携带 Bearer 和 session cookie 返回 400 `AUTH_METHOD_CONFLICT`，无效 Bearer 返回 401，不能降级使用 cookie。登录/退出/会话接口仍是浏览器专用；其余普通业务接口接受任一认证方式；新增 Emby events 使用独立来源认证，见文末扩展目标。

公开健康检查不变。机器文档 `GET /api/v1/openapi.json` 要求认证，但生产不能将其一并关闭；Swagger 页面可关闭。不需要 Agent 去登录网页拿 cookie。

## 4. 必需接口

完整字段、响应和错误见 [REST API 契约](../reference/api.md)。以下路径以 `/api/v1` 为前缀：

| 动作 | 接口 |
|---|---|
| 查看想看/在看/看过 | `GET /collections?status=wish` 等 |
| 精确定位条目 | `GET /works/by-bangumi/{subject_id}`，返回 WorkDetail 和本地 UUID；必要时获取官方元数据建立缓存，不自动收藏 |
| 查看来源、关联及入库状态 | `GET /works/{id}` |
| 读取/解析资源标题建议，不保存 | `POST /resources/inspect`，传 source_url 或 title 之一 |
| 写当前来源、原始标题、确认标签与备注 | `PUT /works/{id}/resource` |
| 搜索 Emby 目标、查看季 | `GET /media/candidates`、`GET /media/series/{item_id}/seasons` |
| 设置或替换当前关联 | `PUT /works/{id}/bindings` |
| 刷新 Emby 观察 | `POST /sync/emby` |
| 查看刷新是否完成 | `GET /operations/{id}` |
| 显式修改观看状态 | `PUT /works/{id}/collection`，沿用 expected_revision 和幂等键 |
| 迁移导出 | `GET /export` |

不增加下载、整理、生成 STRM 或全链路执行端点。OpenAPI 由后端自动生成，不人工维护另一份完整 schema；每个路由说明请求、响应、错误和是否修改本地/远端数据。

## 5. 调用示例

以下是 HTTP 示意，ID/域名/token 均为占位，不是可直接执行的生产命令：

```http
GET /api/v1/works/by-bangumi/123
Authorization: Bearer <ANITRACE_AGENT_TOKEN>
```

读取返回的 `id`，在外部完成资源入库并确认新版本后，记录其来源：

```http
PUT /api/v1/works/<work_uuid>/resource
Authorization: Bearer <ANITRACE_AGENT_TOKEN>
Content-Type: application/json

{"source_url":"https://example.com/release/123","note":"当前版本说明","source_title":null,"tags":{}}
```

可在提交前调用 `POST /api/v1/resources/inspect`，传入资源页 `source_url` 或任意来源的手动 `title`（URL 自动读取支持 dmhy 帖子和蜜柑单集资源页；其它站点返回 SOURCE_UNSUPPORTED，且不联网）。它仅返回 `{source_title,tags,warnings}`，不会保存来源或证明文件入库；确认建议后再提交资源 PUT。PUT 是完整替换，缺省新增字段会清空标题/标签；只改备注时也应传回想保留的标题与标签。人工修正不会在读取/保存时重解析，详见 [资源标签](../reference/resource-tags.md)。

设置对应电影/季后刷新观察：

```http
POST /api/v1/sync/emby
Authorization: Bearer <ANITRACE_AGENT_TOKEN>
Content-Type: application/json

{}
```

返回 202 时查询返回的 Operation ID，默认每 2 秒一次并逐步放慢，避免无限轮询。完成后重新读取 work 的 `media.state` 和 `checked_at`。Operation 成功只代表检查完成；state=present 且观察时间确实更新，才表示 Emby 找到了匹配资源，仍不保证整季齐全或该版本满足质量要求。

收藏 PUT 如果超时且没有收到 Operation ID，保留原 Idempotency-Key，用 `GET /operations/by-request-key/{request_key}` 只读查询；不得立即换 key 重发。404 不是确定未执行，恢复步骤见 [API](../reference/api.md#5-写入与丢响应后的恢复)。

## 6. 保留必要的边界

- 用 Bangumi ID / work UUID 定位，不仅凭标题覆盖来源。媒体关联可以由授权 Agent 明确提交；歧义时询问用户，不靠相似度自动认定。
- 外部收集/整理失败时，不提前覆盖当前来源。新资源确认后再更新；只保留当前版本，不增加资源版本历史。
- 来源和关联是两个独立更新，不保证跨接口原子性。若只完成一部分，明确报告哪一步成功、哪一步失败，读取现状后补齐；不自动删除媒体或盲目回滚。
- 本地来源/关联第一版采用最后一次写入生效，Agent 写前读取最新值，避免与 UI 同时编辑；不宣称已有并发冲突保护。若确有多写入者需求，再增加 ETag/If-Match。
- Bangumi 状态写入继续遵守原有幂等/不确定结果规则，不因是 Agent 就省略保护。HTTP 超时不等于远端一定没有成功。
- 可整体重构；已经有调用者使用的同一 API 版本不要悄悄改语义。破坏性变化换版本或同步迁移调用者，不要求永久保留旧接口，也不固定内部技术。
- 本文不授权当前模型执行真实收集、删除、收藏写入或部署。未来 Agent 在用户给定的任务和权限内执行，不需要产品额外增加逐次确认页面。

## 7. 交付标准

无需打开 Web 页面，使用测试 token 调用 API 就能完成：定位条目→读写当前来源→设置绑定→触发检查→查询结果。自动生成的 OpenAPI 能准确描述这些接口；错误认证、未知条目和上游不可用能返回明确 JSON 错误。接口可用性用 fake provider 验收，真实链路另行授权测试。

## 观看记录扩展目标（分阶段实现）

Web 与受信任 Agent 继续共用 [API 契约](../reference/api.md#7-观看记录-api-目标分阶段实现) 的普通 REST。Agent 可显式补录／修正历史、设置续看点、开启再次观看、确认本轮完成或同步集状态；不得把用户说“以前看过”解释成今天看完。操作的 WatchTime／来源／远端副作用必须清楚，复用幂等键和只读恢复。

2026-10-27 H00 已补齐 [核心请求／响应准备契约](../reference/api.md#8-h00-核心请求与响应准备契约)，含分页、预览过期、批次限制与错误。H01 已实现认证 timeline／watching 查询、watch-records 创建修正撤销、watch-baseline、watch-runs 修正和 resume-point；H02 已接通 watch-actions、章节快照／专用写回与 sync_episode=true。同步集记录需 expected_episode_revision，本地保存与 remote_operation_id／remote_error 分开检查；H04 已发布 bangumi_baseline 的 imports preview／apply 与本地预览分页，apply 使用 Idempotency-Key；导入不写远端，结果丢失时以原 preview_id／原键显式恢复；现用实例未升级，开发入口以生成 OpenAPI 为准。

“本地已保存”与“Bangumi 已同步”分别报告；补录默认不写远端，执行组合动作才按其明确语义改条目。禁止直接改数据库、依赖私有时间线或通过重置已看集制造多刷记录。Emby 专用入站认证不使用普通 Agent token，也不扩展成通用 Webhook／MCP 平台。历史读写不是允许 Agent 自行修改真实服务的授权。
