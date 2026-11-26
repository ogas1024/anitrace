# REST API 契约

这里定义的是 AniTrace `/api/v1`，同时供 Web、用户自己的 Agent 和脚本调用，不是 Bangumi API。调用者不能依赖外部 DTO。后端通过 FastAPI 自动生成 OpenAPI，对照本文验收；不再手写第二份完整 schema。Agent 的最小接入与流程示例见 [Agent REST API](../guides/agent-api.md)。

本文定义接口语义；实际路由与类型以当前生成的 OpenAPI 对照校验，已验证与启用范围见 [STATUS](../STATUS.md)。历史 H 编号用于追溯，不表示还要从该阶段重新实现。

## 1. 通用约定

- JSON UTF-8；字段 snake_case；精确时间为 UTC RFC3339 或 null；新增 WatchTime 的粗日期见第 7 节。ID：work/binding/operation 为 UUID，Bangumi ID 为正整数，Emby/TMDB ID 为字符串。
- 成功返回具体对象；分页为 `items,total,limit,offset`。参数默认 limit=24、范围 1–100，offset>=0；非法值 422。
- 错误统一为 `{"error":{"code":"...","message":"...","request_id":"...","operation_id":null}}`；验证错误也归一。不得把上游原文、token 或堆栈返回浏览器。
- 除 login 和 health 外均需认证；新阶段专用 Emby Webhook 使用独立来源认证，不能变成匿名业务入口，见第 7 节。Web 使用 session，写请求检查 Origin + CSRF，login 也检查 Origin；Agent 使用独立的 AniTrace Bearer Token，不要求浏览器 CSRF。两种凭据同时出现拒绝为 400 `AUTH_METHOD_CONFLICT`；无效 Bearer 不回退到 cookie。auth 路由仅供浏览器，其余普通业务路由可用任一认证方式；Emby events 是前述独立认证例外。
- Web cookie 名为 `anitrace_session`，CSRF 请求头为 `X-CSRF-Token`；登录/session 返回的 CSRF 值仅放前端内存，同源请求携带 cookie。具体有效期、Origin、撤销与开发 HTTP 例外见 [运维认证规则](../guides/operations.md)。
- `Idempotency-Key` 为客户端生成的 UUID，观看状态写入必须带。相同 key+payload 返回同一操作/结果；同 key 不同 payload 返回 409。保留至少 24 小时，未确认操作不提前清理。
- 浏览器不自动重试状态写入。普通成功读请求可由 query 库按规则重试，401 转登录。
- Agent 的 401 表示需要处理自己的访问凭据，不返回登录 HTML。生产通过经认证的 `GET /openapi.json` 提供机器文档，保留清晰 operationId、输入输出、错误和副作用说明；不增加 scopes、capabilities 或专用 Agent 业务层。

## 2. DTO

```typescript
type CollectionStatus = 'wish' | 'watching' | 'completed' | 'on_hold' | 'dropped';
type MediaState = 'unlinked' | 'present' | 'absent' | 'unknown';
type OperationState = 'queued' | 'running' | 'succeeded' | 'failed' | 'uncertain';

interface WorkCard {
  id: string;
  bangumi_subject_id: number;
  title: string;                  // name_cn 非空则优先，否则 name
  image_url: string | null;
  air_date: string | null;        // 日期字符串，不假造精度
  score: number | null;
  rank: number | null;
  collection: { present: boolean; status: CollectionStatus | null; revision: number };
  media: {
    state: MediaState;
    last_known_state: 'present' | 'absent' | null;
    checked_at: string | null;
    stale: boolean;
  };
}

interface WorkDetail extends WorkCard {
  original_title: string;
  summary: string;
  resource: { source_url: string | null; note: string; source_title: string | null; tags: ResourceTags; updated_at: string | null };
  bindings: MediaBinding[];
  links: {
    bangumi: string | null;
    tmdb: { label: string; url: string }[];
    emby: { label: string; url: string }[];
  };                            // 派生导航，不持久化；资源链接直接使用 resource.source_url
}

interface ResourceTags {
  release_groups: string[];
  resolution: '480p' | '576p' | '720p' | '1080i' | '1080p' | '1440p' | '2160p' | '4320p' | null;
  source: 'WebRip' | 'WEB-DL' | 'BDRip' | 'Blu-ray' | 'DVD' | 'HDTV' | null;
  video_codec: 'AVC' | 'HEVC' | 'AV1' | 'VP9' | null;
  video_bit_depth: 8 | 10 | 12 | null;
  audio_codecs: ('AAC' | 'FLAC' | 'Opus' | 'AC3' | 'EAC3' | 'DTS' | 'TrueHD' | 'MP3' | 'PCM')[];
  subtitle_languages: ('zh-Hans' | 'zh-Hant' | 'ja' | 'en' | 'ko')[];
  subtitle_types: ('softsub' | 'hardsub' | 'external')[];
}

interface MediaBinding {
  id: string;
  kind: 'movie' | 'season';
  emby_server_id: string;
  emby_item_id: string | null;
  tmdb_id: string | null;         // season 时为 TV series ID
  season_number: number | null;
  episode_start: number | null;
  episode_end: number | null;
  confirmed_at: string;
}

interface Operation {
  id: string;
  kind: 'collection_write' | 'bangumi_sync' | 'emby_sync';
  state: OperationState;
  created_at: string;
  finished_at: string | null;
  work: WorkCard | null;
  error: { code: string; message: string } | null;
}
```

`present=false` 必须对应 `status=null`；`present=true` 必须有五态之一。新搜索条目产生 work 时 revision=0、present=false，绝不自动收藏。score/rank 是 Bangumi 公共评分排名，不是用户个人评分。

## 3. 路由表

| 方法与路径 | 输入 | 输出与语义 |
|---|---|---|
| `GET /health` | 无 | 200 `{"status":"ok"}`；未就绪 503；不公开外部配置 |
| `GET /openapi.json` | session 或 Agent Bearer | 200，后端实际生成的 OpenAPI JSON；不能公开凭据或私人示例 |
| `POST /auth/login` | `{username,password}` | 200 `{authenticated:true,csrf_token}` + HttpOnly session cookie；失败 401，限流 429 |
| `GET /auth/session` | cookie | 200 `{authenticated:true,csrf_token}`；未登录 401 |
| `POST /auth/logout` | CSRF | 204，撤销服务端会话并清 cookie |
| `GET /collections` | `status` 五态必填，`q` 可选，仅过滤本地名称；`media=all/present/absent` 默认 all；`sort` 可选，见下文 | `WorkCard` 分页，仅 collection.present=true；先筛选再分页 |
| `GET /recommendations` | `limit` 默认 3，最多 12 | `{items:WorkCard[],total:number}`；从全部想看抽样，不写状态 |
| `GET /search` | `q` 1–200 字符；limit 默认 24、最多 50，offset>=0 | `WorkCard` 分页；外部动画搜索，缓存结果为 work；已有收藏关联本地快照 |
| `GET /works/{id}` | UUID | `WorkDetail`；未知 UUID 404 |
| `GET /works/by-bangumi/{subject_id}` | Bangumi 正整数 ID | `WorkDetail`；本地缺少时查询官方动画条目并建立 work 缓存；不自动收藏；上游不存在 404、非动画 422、不可读 502/503 |
| `PUT /works/{id}/collection` | `{status,expected_revision}` + 幂等键 | 已确认 200 `{work,operation_id}`；未确认 202 `Operation`；冲突 409 |
| `PUT /works/{id}/resource` | `{source_url,note,source_title?,tags?}`，URL/note 必传 | 全量替换，200 resource；新增项省略时清空为 null/空标签，不改收藏、不请求外站 |
| `POST /resources/inspect` | `{source_url}` 或 `{title}`，仅选其一 | 200 `{source_title,tags,warnings}`；分发支持的站点读取器或纯文本解析，只给建议，不保存 |
| `GET /media/candidates` | `work_id` 必填、`q` 可选，分页 | `{items:MediaCandidate[],total,limit,offset}`；只读查询，不保存绑定 |
| `GET /media/series/{item_id}/seasons` | Emby series ID，分页 | 同上，类型仅 season；未配置返回 503 |
| `PUT /works/{id}/bindings` | `{targets:BindingInput[]}` | 200 `{bindings:MediaBinding[]}`，事务性替换当前绑定，空数组表示解除；不操作 Emby |
| `POST /media/auto-link` | `{}` | 202完整后台扫描任务；从Emby现有清单匹配收藏，重复启动复用同一运行任务；不接受after游标 |
| `GET /media/auto-link` | 无 | `{job:MediaLinkJob|null}`，恢复最近任务／阶段／计数／结果；刷新不重新扫描 |
| `GET /media/auto-link/{job_id}` | UUID | 单个任务状态与结果；执行状态queued/running/succeeded/failed |
| `POST /media/link-previews/{preview_id}/apply` | `{choices:[{work_id,item_id}]}`，最多 1000 项 | 重新核验后事务保存用户所选电影／季，200 `{linked}`；已有绑定／收藏变化或过期返回 409，保留资料 |
| `GET /preferences` | 无 | `{show_ratings:boolean}` |
| `PATCH /preferences` | `{show_ratings:boolean}` | 保存并返回偏好；拒绝未知字段 |
| `GET /integrations` | 无 | `IntegrationStatus[]`，见下；无 token/URL/密码 |
| `POST /sync/bangumi` | 空对象 | 202 `Operation`；已有任务返回同一个 ID |
| `POST /sync/emby` | 空对象 | 同上；未配置 503 |
| `GET /operations/by-request-key/{request_key}` | 幂等键 UUID | 200 `Operation`；仅查询本地已记录操作，不发外部写入；未知键 404 |
| `GET /operations/{id}` | UUID | `Operation`；读取本身不再次写上游 |
| `GET /export` | 无 | JSON 附件，符合 export-v1 schema；Cache-Control: no-store |

收藏排序支持 `default`（沿用原顺序）、`score_asc/desc`、`updated_asc/desc`、`name_asc/desc`。全量筛选和排序先于分页。站点评分、收藏更新时间缺值排在末尾，同值按 Bangumi 条目 ID 升序。名称使用页面显示名，按 SQLite NOCASE 排序。收藏更新取官方条目收藏的 `updated_at`，统一转为 UTC，只表达上游报告的更新时间。旧库迁移后该缓存为空，下一次成功同步填充。数据库备份保留缓存，v2 JSON 导入后通过同步重建。

媒体输入与输出：

```typescript
interface MediaCandidate {
  item_id: string;
  kind: 'movie' | 'series' | 'season';
  name: string;
  year: number | null;
  tmdb_id: string | null;
  season_number: number | null;
  series_item_id: string | null;
  match_reason: string;           // 仅解释候选，不能表示已经确认
}
interface BindingInput {
  kind: 'movie' | 'season';
  emby_item_id: string;
  episode_start: number | null;
  episode_end: number | null;
}
interface IntegrationStatus {
  provider: 'bangumi' | 'emby';
  configured: boolean;
  state: 'not_configured' | 'ready' | 'syncing' | 'error';
  last_attempt_at: string | null;
  last_success_at: string | null;
  error_code: string | null;
  account_label: string | null;    // 已登录管理员可见的账号名/服务器名
  has_collection_snapshot: boolean; // Bangumi 本地有快照或完整同步记录；导入后可离线浏览，仍须同步才可写
}
```

服务端从 Emby 查实 BindingInput 指向的类型、服务器、TMDB 与季号后再保存；不信任客户端提供的外部身份。movie 必须无范围；season 范围成对为空或成对非负整数且 start<=end。不能确认目标时返回错误并保留旧绑定。来源 URL 最长 4096，note 最长 2000，targets 最多 20；不接受任意 URL 作为媒体候选接口参数。

自动关联的名称／日期核对、范围碰撞、预算与短期建议失效规则见 [Emby 候选与自动关联](integrations.md#22-候选与人工确认)。只写本地媒体关系，不创建观看事实。`POST /sync/emby` 的 operation 在结束时另带 `media_summary`（`checked_targets/present_targets/absent_targets/unknown_targets/unlinked_works`），失败与未知不当成未入库。

资源与绑定 PUT 是全量替换当前值，不是追加历史。第一版本地编辑采用最后写入生效，不新增 revision 字段；它们是独立事务，不宣称两个请求一起原子提交。Agent 更新前读取当前内容，遇部分失败应报告并读取现状后处理。收藏写入则继续使用已有 expected_revision 和幂等规则。

来源 URL 必须是有主机名的完整 HTTP(S) 地址，不含账号密码、空白、控制字符或反斜杠；协议名保存为小写，其他 URL 文本不改写。null 表示清空，空字符串不是有效 URL；浏览器把空输入转换为 null。资源 PUT 只验证和保存，不访问来源网站。

`source_title` 可空，非空时不能全为空白，最长 1000。`tags` 拒绝未知字段和未知枚举，数组元素非空且唯一；发布组最多 8 个，每个最长 100。空对象补齐所有空值，GET 始终输出完整 tags；省略 source_title/tags 不保留旧值。inspect 按站点读取器验证资源 URL（当前自动读取只实现 dmhy），或接收任意来源的 1–1000 字符非空白标题；不使用 work ID，也不创建数据库记录。读取失败 502，允许直接保存链接或手动输入标题。见 [完整解析与交互规则](resource-tags.md)。

### 派生外链与示范边界

`PUT /api/v1/works/{work_id}/tmdb` 接受 `{"url":"https://www.themoviedb.org/tv/54950"}`，返回更新后的 WorkLinks。支持电影、剧集、具体季；自动规范化为纯 ID 路径。`{"url":null}` 恢复自动匹配。详情的 `links.tmdb_source` 为 manual、emby、wikidata 或 null，按此顺序选取。手动修正按作品随 v2 导出为可选字段 `tmdb_override`。旧导入文件可继续使用。

外链由后端根据真实 subject ID、TMDB 对应关系及经过核对的 Emby 浏览器路由组装。Emby 项目链接逐绑定检查，只在该目标新鲜 present 时返回，缺已核对的浏览器对象模板/关系则空数组；不把 API key、用户凭据或私有 API 路径放进 URL。该派生字段不改变导出格式。收藏筛选的 total 是筛选后的数量；unknown/unlinked/stale 不命中 present/absent。正式 Bangumi 搜索保持上游分页契约，不能把单页过滤后的数量当全局 total。

本地范例另外注册 `GET /demo/catalog`（status 可选、q、media、limit/offset）与 `GET /demo/recommendations`，都返回 WorkCard 分页。仅 `app.demo` 中存在，正常入口不注册；数据范围是固定公开条目与人为状态，不调用真实收藏/搜索。正式客户端不得调用这些路由，也不能将其作为失败回退。

本地示范另有 `PUT /demo/works/{id}/collection`：严格输入 `{status, expected_revision}`，成功 200 WorkDetail，旧 revision 返回 409，错误不改状态；只修改 demo 数据库，正常入口不存在此路由。正式收藏写入仍执行前述幂等键、远端预检与不确定结果确认，不能直接照搬 demo 写函数。

## 4. 错误分类

| HTTP | code | 前端处理 |
|---|---|---|
| 400 | `AUTH_METHOD_CONFLICT` | 只使用一种认证，不混用 cookie 与 Bearer |
| 401 | `AUTH_REQUIRED` / `INVALID_CREDENTIALS` | 登录，不把外部 token 过期混为本地退出 |
| 403 | `CSRF_REJECTED` | 刷新会话后由用户重试，不绕过检查 |
| 404 | `NOT_FOUND` | 条目或操作不存在 |
| 405 | `HTTP_ERROR` | 调用的方法不受支持 |
| 409 | `STATE_CHANGED` / `REVISION_CONFLICT` | 刷新条目，重新选择；错误响应可附最新 WorkCard 为 `current_work` |
| 409 | `BUSY` / `IDEMPOTENCY_CONFLICT` / `SYNC_REQUIRED` | 等当前任务结束、修复请求键，或先完成首次/恢复后的同步 |
| 422 | `VALIDATION_ERROR` | 标出输入问题，保留表单 |
| 422 | `TARGET_INVALID` | 只能确认电影或具体季；目标失效时保留旧绑定并重新搜索 |
| 502/503 | `TARGET_UNREADABLE` / `LIBRARY_UNAVAILABLE` / `RELINK_REQUIRED` | 核对库范围或重新关联，保留来源与旧关系 |
| 422 | `SOURCE_UNSUPPORTED` | 站点尚无自动读取器；零外网请求，提示粘贴标题，仍可记录来源 |
| 429 | `RATE_LIMITED` | 遵守 Retry-After，不自动重放写入 |
| 502 | `SOURCE_UNAVAILABLE` | 读取来源标题失败，保留草稿，可粘贴标题；不影响已有资源 |
| 502/503 | `UPSTREAM_UNAVAILABLE` / `PROVIDER_AUTH_FAILED` / `IDENTITY_CHANGED` / `NOT_CONFIGURED` / `COLLECTION_UNREADABLE` | 保留缓存并显示简短提示 |
| 503 | `STORAGE_UNAVAILABLE` | 本地数据暂时不可用，保留表单，不报告保存成功 |
| 500 | `INTERNAL_ERROR` | 显示脱敏错误与请求编号，不展示堆栈或自动重放写入 |

`UPSTREAM_REJECTED` 表示上游明确 4xx 拒绝；`INCONSISTENT_SCAN` 表示分页矛盾，整轮失败且保留完整旧快照。配置凭据变更后连接状态显示 `SYNC_REQUIRED`，成功全量同步后才恢复写入。

不确定写入必须返回 202，不得伪装成确定失败诱导重复点击。对同一 work 有 uncertain 操作时禁止新写入，先只读确认；`POST /sync/bangumi` 应一并处理这些确认。provider_auth_failed 不得撤销用户本地登录。

## 5. 写入与丢响应后的恢复

正式收藏 PUT 的 200 结构为 `{work:WorkCard,operation_id:UUID}`，202 直接返回 Operation。不能把 demo 的 WorkDetail 返回形状用于正式客户端。`expected_revision` 是非负整数，status 只接受五态，禁止未知字段或个人评分/评论等附带字段。

幂等检查顺序：认证和输入校验 → 查询 request key → 若同 key 同 work/status/expected_revision 已存在，返回已记录结果（不因旧 revision 再失败） → 不同输入返回 IDEMPOTENCY_CONFLICT → 新请求检查 revision/锁/同步基线与未决操作。键的作用域是本 AniTrace 单用户实例，Web 和 Agent 共用。

在向 Bangumi 发写请求前，先持久化操作 ID、唯一 request key、work ID、目标 status、expected_revision、输入摘要及状态。不能先写远端再补记录。操作受理后、写请求执行及结果持久化之间的崩溃要通过只读确认处理，不能借重启重放。幂等结果保留至少 24 小时；未决操作不因过期被删除。

如果浏览器/Agent 没拿到 PUT 响应：

1. 保留原 request key，调用 `GET /operations/by-request-key/{request_key}`。该路由与 `/operations/{id}` 都受业务认证保护。
2. 找到操作则按 ID 查询，succeeded 时用回执中的 work 更新搜索卡片；uncertain 可等待后台确认，或手动请求 `POST /operations/{id}/confirm-collection` 核对这一条收藏。服务器忙时返回已有状态，终态重复查询返回原结果。
3. 404 仅代表当前未查到记录，可能原请求仍在到达/处理中；不是立即重发的许可。短暂有界查询后仍无记录则显示“未找到请求记录，请刷新状态后确认”，保留请求键供排查。
4. 原请求未记录时不自动补发。用户显式决定再次修改后使用新操作，仍必须经过服务端远端预检和同 work 未决检查；已到目标则只确认，不做冗余写入。

上述两种 GET 操作查询都只读本地。手动核对只读取所选操作的远端状态，沿用身份校验与未收藏的确认规则。设置中的全量同步仍可处理未决结果，包括需要新完整快照核实的缺失收藏。

| Operation 状态 | 解释与恢复 |
|---|---|
| queued/running | 当前进程正在处理；不是离线修改队列，查询不会启动另一份任务 |
| uncertain | 写结果未确认；可有限读回，仍不可读则保持未决并阻止该 work 新写入 |
| succeeded | 已确认目标状态（或同步任务完整结束）；客户端重新读取最终 work |
| failed | 已明确拒绝、任务中断，或读回未确认目标；保留具体脱敏错误，不把任务成功等同媒体存在 |

重启时未结束的 collection_write 转 uncertain；中断的只读同步转 failed 并保留上次完整快照，后续可以重新开始完整扫描。读回为其他状态时将收藏快照更新为远端值，操作标 failed/STATE_CHANGED，允许用户在看到新状态后选择下一步。每个新显式收藏操作首次确认成功时推进 `revision`（包括只确认已在目标的 no-op），用来使更旧的页面意图失效；同 key 重读结果不重复推进。只读同步/预检仅在 present/status 变化时推进，单纯更新时间不推进；任何恢复结果都不能回滚 revision。

2026-10-27：`PUT /works/{id}/collection` 的输入与公开 `{work,operation_id}`／202 Operation 响应保持不变，内部同时维护条目级观看轮次。确认在看开始／继续，确认看过完成一次，其他三态保留未完成轮次；相同状态不增加事实。先持久化 `StateInput(action=set_state,status,expected_collection_revision,watch_time)` 与意图，再写远端；确认后同事务发布状态与开始／完成。失败或未决不发布假完成，恢复只读、同键一次；操作仍为 `collection_write`，v2 保留 StateInput／StateResult，无新增表迁移。旧 `watch-actions` 仅作兼容与旧意图恢复，页面不再使用，其先存事实语义不扩展到新五态路径。

同 key 结果重放仍遵守 HTTP 语义：已确认成功为 200；正在执行或未决为 202；已确定失败重放记录的错误状态码/错误体，不以 200 包装 failed。持久化结果须包含足够信息重建该响应。

操作确认时的快照和记录结果不是永久当前状态；后来其他操作可能已改变收藏。幂等重读返回原操作结果，调用方再读 work 获取最新状态。操作查询不存在列表式 `GET /operations`，不要自行增加全量操作管理后台。

## 6. 契约检查

前端类型不能含外部 token 或 Emby 原始路径。自动化应覆盖枚举、null、分页边界、资源清空、幂等、202 确认、409 新旧版本冲突。数据库/JSON 导入恢复不对公网提供接口：使用离线 CLI，见运维文档。

Agent 可通过已有同步接口刷新并查询 Operation；202 只代表受理，Operation succeeded 只代表检查完成，最终入库状态必须重读 work。完整链条的收集/整理/STRM 动作不在 AniTrace 第一版 API 内。

## 7. 观看记录 API 目标（分阶段实现）

以下是新阶段的接口责任与工程默认路由，不是当前 OpenAPI。页面操作与本地历史是核心；Emby events、来源 emby 的历史导入与映射／证据处理属于可选 H05，缺少这些端点或配置不阻塞核心。H00 在实现前固定核心请求／响应 DTO 与示例，后续由 FastAPI 自动生成机器契约；不得让调用者猜输入。第 1–6 节除后述五态观看语义外保持可用；2026-10-27 起 collection PUT 明确统一维护本地开始／完成轮次，远端仍只发送 type，官网同步只更新快照。当前行为见第 8 节及观看专题。

### 数据与输出

- WatchTime 使用 [架构与数据](architecture.md) 的判别结构，不能用一个 nullable timestamp 丢失年份／范围语义。记录含 id/work_id/run_id?/episode_id?/kind/watch_time/recorded_at/source/revision/retracted；kind 区分 started/paused/resumed/abandoned、episode_completed、work_completed；前四类由明确观看动作产生，外部快照变化不伪造它们；来源输出脱敏，不透传 Emby 原始对象。
- 本地记录写入返回明确的 `local_result` 与可空的 `remote_operation_id`；前者可为 saved/unchanged，远端结果通过操作查询给出。整体 201/200 只证明本地保存；UI 必须分别呈现同步结果，不能解释为 Bangumi 成功。
- 组合观看动作返回意图 ID、可空的轮次／记录 ID、operation_id 与已确认 collection；202 仍表示远端未确认。开始／再次观看的 draft 不算已激活；完成事实可已保存而远端未确认，见 [观看记录](../product/watching-history.md)。
- 新增轮次、记录、进度锚点、集快照有独立 revision；收藏仍用 collection revision，不拿一个全局时间戳代替全部并发控制。所有本地历史增改／撤销与远端写入带 Idempotency-Key；修正带 expected_revision，同键同输入重读不重复入账；历史创建身份与撤销抑制长期保存，不沿用普通操作结果到期后可重新创建的语义。
- Operation 的 kind 在实现时增加观看组合动作／章节写入／历史导入类型，并提供目标逐项结果；扩展前同步前端类型。普通 GET operations 继续只读本地，不触发远端写入。

### 路由责任

以下路径均相对 `/api/v1`；未发布的路径可在 H00 合理调整，但须同步本文、UI 与验收，不并存两套同义接口。

| 路由 | 最低输入／输出与副作用 |
|---|---|
| `GET /timeline` | work_id/run_id 可选；时间范围、unknown 分组、IANA timezone 与分页；返回本地记录及可展开分组信息，不访问上游 |
| `GET /works/{id}/watching` | 本地基线、轮次、当前续看线索和可忽略的外部状态提示；不自动开启轮次 |
| `GET /works/{id}/episodes` | 章节元数据、Bangumi 当前状态及本轮记录分开输出；允许按需读取缓存缺失，失败不伪装空集列表 |
| `POST /works/{id}/watch-actions` | action=start/rewatch/pause/resume/finish/abandon；run_id 按动作要求，WatchTime、expected_collection_revision 及已有 run 的 expected_revision；共用远端预检，持久化组合意图 |
| `POST /works/{id}/watch-records` | kind=episode_completed/work_completed；可空 run_id、相应 episode_id、WatchTime、明确 sync_episode 布尔值；纯历史补录默认 false；work_completed 记录本身不修改条目状态，修改条目用 finish 动作 |
| `PUT /works/{id}/watch-baseline` | 明确曾看过与 WatchTime、expected_revision；补历史基线，不制造一次新观看、不改远端；来源关联保留 |
| `PATCH /watch-runs/{id}` | expected_revision；修正已有轮次起止时间／明确结束结果，与对应经历记录在同一事务内更新；不通过此接口开启新轮或修改收藏 |
| `PATCH /watch-records/{id}` | 可修改 WatchTime、正确的本作品章节／轮次关联，expected_revision；禁止改 work 身份或伪造来源；不自动改远端 |
| `POST /watch-records/{id}/retract` | expected_revision，撤销并保存抑制依据；不取消 Bangumi 已看 |
| `PUT /works/{id}/resume-point` | 可空 run_id、episode_id、可空 position_seconds、expected_revision；只更新续看锚点，不制造完成事件；null 位置表示集级锚点 |
| `PUT /works/{id}/episode-collection` | 明确 episode_ids、目标集状态、expected_episode_revision；批量写明确集合并验证，不能混入其他 work；不产生实际观看日期 |
| `POST /works/{id}/episode-undo` | 本地软撤销：`run_id` 可空、`episode_id`、`records:[{id,revision}]`；列表必须准确覆盖该上下文内这集当前有效记录，过期或新增记录均 409，最多 2000 项；MutationResult，需认证、CSRF 与 Idempotency-Key |
| `POST /history/imports` | 来源 bangumi_baseline/emby、preview/apply、apply 引用预览标识；核心只读本地收藏快照预览／去重应用，Emby 来源读取留 H05；绝不自动写远端 |
| `GET /history/imports/{preview_id}` | 本地预览分页与过期／身份检查；不重新拉取上游、不应用候选 |
| `POST /integrations/emby/events` | 独立来源鉴权；校验、去重、持久化规范化事件；受理不等于生成观看记录，禁止使用普通业务 API 的全权限凭据 |

H00 核心细节已于 2026-10-27 固定在第 8 节和 [外部接入](integrations.md)。H01 已发布 timeline／watching 查询、watch-records 创建修正撤销、watch-baseline、watch-runs 修正和 resume-point；H02 已新增 watch-actions、episodes／episode-collection 与 sync_episode=true 的独立远端结果；H04 已发布 bangumi_baseline 的 imports 预览／应用与分页；events／Emby 导入已在 H05 本地实现，真实 Webhook 未联调，现用实例未升级。H05 的映射、证据处理、独立接收与开关已固定并本地实现，准确路由与边界见 [Emby 观看](emby-watching.md#业务-api-和预算)。

### 分页、认证与异常

- timeline 分页单位为逻辑历史项（有效观看记录或每作品一项历史基线），total 是过滤后项数，不是观看次数；分组仅展示，同一天跨页时 UI 合并，不能把单页分组数冒充全局 total。unknown 分组独立查询；同条件按 02 的时间／UUID 稳定排序。无日期过滤的默认视图为已知时间，另提供未知数量与入口。
- 所有历史查询／编辑／导入都沿用 session+CSRF 或 Agent Bearer；新增路由必须回归未认证、混合凭据、旧 revision、跨作品引用、恶意文本与错误分页。外部输入不是指令。
- Emby events 只有独立配置的来源认证可调用，不接受 cookie／普通 Agent Bearer 替代；默认关闭。来源认证失败 401，非法 payload 422，存储不可用 503；重复事件响应受理但不重复处理。上游完整鉴权方案确定前不得启用生产接收。
- 自动记录、手动记录和本地修正可在 Bangumi 故障时保留；普通状态／章节写回仍遵守现有同步身份基线、锁、预检、204、202、409 和 no-replay 规则。
- 批量章节写入若部分确认，逐目标保留已确认／未确认结果，不再发整批；结果未知只读确认。手动重试是新显式差异操作，不是复用旧请求重放。
- 记录同步回流只更新快照／操作结果，不新增观看历史。首次导入／恢复不触发写回；从备份恢复的未决组合意图只读核实后落本地一次。

## 8. H00 核心请求与响应准备契约

日期 2026-10-27；用于 H01–H04 分阶段实现。H01 已发布上一节列明的本地路由；H02 已在生成 OpenAPI 发布 watch-actions、episodes／episode-collection 与 sync_episode=true；H04 已发布 bangumi_baseline imports。章节同步必须同时提供 expected_episode_revision；本地历史的 201 不表示远端成功，remote_error 是可空错误码，详情查询 remote_operation_id。路由沿第 7 节，业务输入严格校验并禁止额外字段、bool 代替整数、非有限数值。UUID／正整数章节 ID／非负 revision 均在边界验证；响应中的 ID、revision、recorded_at、source 由服务端产生，不接受客户端伪造。所有历史写请求带 UUID `Idempotency-Key`；同键同规范化输入恢复原结果，同键不同输入 409。JSON 键顺序不改变输入身份。

### 时间、列表与章节 DTO

`WatchTime` 的完整形态如下；每个分支只允许表中字段，日期和 IANA timezone 必须实际有效，exact.value 必须带 offset（允许 Z）。它表达瞬时，timezone 保留日历展示语义，不要求 value 的 offset 与 timezone 相同；输出 exact.value 归一为 UTC，保留 timezone，输出也能合法读回。

| precision | 示例 |
|---|---|
| exact | `{"precision":"exact","value":"2026-10-26T23:40:00+08:00","timezone":"Asia/Singapore"}` |
| day | `{"precision":"day","value":"2018-07-03","timezone":"Asia/Singapore"}` |
| month | `{"precision":"month","value":"2018-07","timezone":"Asia/Singapore"}` |
| year | `{"precision":"year","value":"2018","timezone":"Asia/Singapore"}` |
| range | `{"precision":"range","from_date":"2020-07-01","to_date":"2020-08-31","timezone":"Asia/Singapore"}` |
| unknown | `{"precision":"unknown"}` |

GET `/timeline` 参数固定为 `work_id?`、`run_id?`、`time=known|unknown`（默认 known）、`from_date?`、`to_date?`（含边界）、`timezone`（默认 UTC，页面显式传浏览器 IANA 时区）、`limit=24`（1–100）、`offset=0`（非负）。可选 standalone=true 仅返回无轮次记录并排除基线，禁止与 run_id 同用。unknown 禁止混用日期过滤；仅一个日期界表示开放区间。run 和 work 同传时必须匹配。所有数据源均为本地；只选未撤销记录和基线，草稿意图、进度锚点、同步日志不作为时间线事件。

响应为 `{items,total,limit,offset,unknown_total}`。items 用 `item_type=record|baseline` 区分；record 为第 7 节字段，baseline 为 `{id,work_id,watch_time,source,revision,previously_watched:true}`，不带伪造 run／kind／次数。两者附最小 work 摘要 `{id,bangumi_subject_id,name,name_cn,image_url}`。unknown_total 应用同一 work/run 条件但不应用日期过滤；baseline 没有 run，指定 run 时不返回 baseline。分组键由用户日期／work／run 派生，baseline 独立一组；不增加会被误解为真实日期的排序时间字段。已知时间按区间上界、下界、UUID 倒序；未知按 UUID 倒序。offset 遍历期间有修正时客户端失效旧页并重新加载，不承诺多请求数据库快照。

H03 的 timeline record 另带可空 `episode`（EpisodeIdentity），只从本地身份批量读取；不改变历史项或创建上游请求。仅 exact/day 合并到自然日；month/year/range 用原精度标签分组，不补成某日。source 的核心公开形态为 `{kind:manual|bangumi_baseline,import_id:UUID|null}`，记录目前只用 manual，基线允许两者；来源关联细节仍本地保留且不可由编辑输入覆盖。`provider_updated_at` 是上游状态时间转 UTC 或 null（原值 0），不是 WatchTime，也不参与历史排序。

过滤例：`time=known&from_date=2018-07-01&to_date=2018-07-31&timezone=Asia%2FSingapore` 会命中 year=2018、month=2018-07 和相交 range，保留原精度；`2018-08-01` 的 day 不命中。exact=2018-06-30T16:30:00Z 在此时区属于 7 月 1 日，会命中。unknown 不进入上述结果或年度次数。基线只是“曾经看过”，即便补日期也不声明一次精确完成次数；记录总数不作为观看次数。

GET `/works/{id}/watching` 返回 `{baseline,runs,current_run,resume_point,hint,episodes,run_progress}`（H03 的 episodes 为此作品本地已核验章节身份，用于离线名称／续看展示，不刷新上游），baseline/current_run/resume_point/hint 可空，episodes 为数组；runs 按创建顺序倒序、每页 24／最多 100，支持 limit/offset 并附 total，current_run 不受该页限制；hint 为可空的外部状态差异码，不生成观看事实。Run 输出 `{id,work_id,state,result,start_time,end_time,revision}`，时间为 WatchTime，未结束的 end_time 为 unknown，result=null；ended 的 result 为 completed/abandoned/unknown。独立 `record` 可不属于 run；作品时间线仍查询 `/timeline?work_id=...`。

GET `/works/{id}/viewings?limit=24&offset=0` 为作品历程统一读取，沿用业务认证，limit 为 1–100；返回 `{items,total,limit,offset,loose_episode_count}`。每项 `{number,run,completion}` 必须恰有一个非空依据：非 draft 的 Run，或未撤销且 run_id=null 的 work_completed Record。基线／零散集／草稿不计，已归轮完成不重复计；loose_episode_count 只计独立有效集记录。number 从完整本地集合的 1 开始，按本轮最早有效日期／独立完成日期排列，未知回退到录入时间，之后以录入时间和 UUID 稳定破同，倒序分页；修正日期／归轮／撤销后重算。单请求页、计数与编号共用只读 SQLite 快照，零上游请求，不写新数据或导出字段。页面 total<=1 直接显示整部时间线，>1 才按 number 分组，不用基线加偏移量。

`/timeline?standalone=true&episodes_only=true` 只返回零散有效集记录，不重复包含已作为一次观看显示的独立整部完成或基线。episodes_only 默认 false，可与原有时间／作品筛选组合。总时间线中同日、同作品、无轮次的多个整部完成各自为一组；普通同轮集记录仍按自然日聚合。

GET `/works/{id}/episodes` 返回 `{items,total,limit,offset,episode_revision,checked_at,stale,refresh_error}`；本地分页默认 100／最多 200，不把客户端分页直接透传上游。每项 `{episode_id,episode_type,sort,name,name_cn,episode_status,provider_updated_at,run_completed}`。episode_status 为 03 的四态或 null（未知），run_completed 仅由选定 run 的本地有效记录推导，默认选 current_run；允许 `run_id`，跨作品拒绝；`refresh=true` 显式刷新，其余读取复用凭据一致的 15 分钟状态／24 小时公开元数据缓存，同目标并发合并。失败有旧快照时返回旧数据＋stale/error；从未成功读取时返回错误，不能响应伪造空列表。`episode_revision` 为该 work 完整章节快照 revision，不是上游 updated_at；只有完整快照或经确认的目标状态改变时递增。

### 写入输入与结果

| 路由／动作 | 请求字段与约束 |
|---|---|
| POST watch-actions | 必填 action、watch_time、expected_collection_revision；start/rewatch 必须 run_id=null、expected_revision=null，其他动作必须带现有 run_id 与 expected_revision。finish 允许两者均 null，表示无已知开始的一次完成；watch_time 未知也可保存明确事实。start/rewatch 创建新轮，已有 active/paused 则 409；pause 仅 active，resume 仅 paused；finish/abandon 结束本轮。再次提交已结束轮的不同动作拒绝，不新增第二份完成 |
| POST watch-records | 必填 kind、watch_time；run_id/episode_id 默认 null，sync_episode 默认 false。episode_completed 必须 episode_id，work_completed 禁止 episode_id 且 sync_episode 必须 false。run_id 可空；向已结束轮补录允许，但不能由此再次开启轮次。sync_episode=true 时还必须 expected_episode_revision；false 时禁止此字段。本地记录先入账，远端预检失败单独报告，不丢历史 |
| PUT watch-baseline | previously_watched 必须 true、watch_time、expected_revision；只修正“曾看过”的基线，不删基线来源、不增加一刷；初次 revision=0 |
| PATCH watch-runs | expected_revision 必填，start_time/end_time/result 至少一项；不可改 work、创建轮次或直接改 state。仅 ended 可补 result；completed/abandoned 的明确结果与唯一有效完成／放弃记录在同事务内建立或修正，撤销唯一依据则降为 unknown。start_time/end_time 为 WatchTime，互相有确定矛盾时 422 |
| PATCH watch-records | expected_revision 必填；watch_time/run_id/episode_id 至少一项。可显式 null 解关联；仍遵守 kind 的集 ID 规则及同作品约束。kind/source/work_id 不可改；不触发远端写 |
| POST retract | 仅 expected_revision；重复撤销同键返回原结果，新键对已撤销行返回 unchanged；不撤销上游状态 |
| PUT resume-point | 必填 run_id（可 null）、episode_id、position_seconds（null 或 0–86400）、expected_revision。默认仅位置锚点，保持旧语义；complete_through=true 时 position_seconds 必须 null、expected_episode_revision 必填，可提供 watch_time，按完整章节快照累计将本集及之前同类型章节补为本轮／独立已看。新增及已有未知日期记录统一用 watch_time，已有明确日期保留，不重复新增；不传／null 兼容旧请求，补 unknown 而不改旧日期。页面默认显式传当前时间。可同时 sync_episode=true；本地事实／锚点／远端意图同事务落盘，远端失败不回滚。非累计模式禁止 sync_episode=true、expected_episode_revision 或 watch_time |
| PUT episode-collection | episode_ids 为 1–100 个唯一正整数，status 为 uncollected/wish/completed/dropped，expected_episode_revision 必填；只改本次差异集合，不产生观看记录；不得传 sort 范围或混入其他作品 |

累计动作的范围由服务端按核验快照的 episode_type 与 sort 选择，不依赖前端加载的页、不虚构缺失编号；包含同类已抛弃章节，不含其它类型／后续章节，不自动完成条目。旧 resume 请求的摘要保持不变，同键仍恢复原结果。无 current run 时，episodes 的 run_completed 表示独立有效集记录，确保关闭同步也能显示本地已看。

累计同步可覆盖完整有界快照（最多 2000 章）；逐请求最多 100 个 ID，中途失败／未决立即停止，剩余不再发送，恢复只读确认。v2 导出的意图 payload 集合上限相应放宽为 2000，外部 episode-collection 输入上限仍为 100；导入保留累计事实、锚点、请求键及全部逐集结果，无存储迁移。

带时间的累计意图在 export v2 payload 中保存可选 `completion_watch_time`，用于恢复原请求摘要；这是本地上下文，不发送给 Bangumi。旧导出缺少此字段仍可读取，旧请求键保持兼容；旧版应用可能拒绝带新字段的导出，恢复应使用支持该字段的版本。已有记录不做批量时间迁移。

集列表每项新增 `completed_records:[{id,revision}]`，仅含当前轮次或无轮次上下文的有效记录，供撤销冻结引用；不计单集重看次数。episode-undo 不修改五态、轮次和其他轮次记录；与已完成锚点相同的集回到 `position_seconds=0`，锚点身份保留。页面可另用一个新请求键调用既有 episode-collection 设为 uncollected；两阶段结果独立，本地撤销成功不能因远端拒绝而回滚。结果未知时本地按原键／原输入确认，远端仅只读确认。

所有输入均拒绝未声明字段，表中的字段省略规则也是判别约束。作品级历史可以无章节；episode_completed 必须有已核验身份，元数据尚未可读时保留页面草稿，不能编造 episode ID。

H01 补录关联轮次的 work_completed 会在同一事务结束该本地轮次并建立唯一完成依据；不改变 Bangumi 收藏。撤销或移走依据使旧轮结果回到 unknown，不重开轮次。watch-runs 的修正同步修改对应开始／结束记录，不允许用修正接口创建轮次。创建键重读返回最初保存的结果快照，可能包含后来已修正／撤销的旧 revision；它不代表当前状态，调用方须重读 timeline／watching。

本地 mutation 新建返回 201，修改／unchanged／同键恢复返回保存的 200 或原响应；统一结果 `{local_result,baseline,run,record,resume_point,remote_operation_id,remote_error}`，无关对象为 null。sync_episode=false 时两个 remote 字段均 null；true 时操作先落盘，远端不可写仍保留可查询的 failed operation 与错误。普通记录保存的 201 不承诺远端成功，也不使用 202 混淆本地事实。

组合动作返回 `{intent_id,local_result,run,record,operation_id,collection}`，local_result=saved|unchanged|pending；collection 为最新已确认快照。start/rewatch 未确认时 run 只可为 draft；完成／暂停事实已保存但远端未知时为 saved。全部确认 200，远端待确认 202；上游明确拒绝按现有 4xx/5xx 错误体返回并附 operation_id，客户端按该 ID 查询已保存的本地事实。操作查询结果增加 `{intent_id,local_result,run_id,record_id,episode_results}`；每集 `{episode_id,state,error_code}`，state=confirmed|unchanged|failed|uncertain，不把部分完成压成一项成功。

### Bangumi 基线预览与应用

POST `/history/imports` 的核心来源仅 `bangumi_baseline`，输入判别为 preview 或 apply；H04 已本地实现；H05 的 source=emby 预览生成疑难证据，详见 [Emby 观看](emby-watching.md)，不沿用 BGM 的基线回执 DTO。preview 是只读业务预览，不要求 Idempotency-Key；apply 必须提供。两者均受业务认证和浏览器 CSRF 保护。

```json
{"source":"bangumi_baseline","mode":"preview"}
```

预览只读最近成功的本地完整收藏快照，返回 200 `{preview_id,expires_at,counts,items,total,limit,offset}`。默认展示前 24 项，读取后续页使用 `GET /history/imports/{preview_id}?limit=24&offset=24`，纯本地、相同认证。候选为 present+completed；结果逐项标记 create_baseline/keep_existing/covered_by_history，不把有明确完成记录的作品补成第二次；已有导入身份仍阻止重复入账，不通过重导入还原已撤销记录；已有被撤销的整部完成也列为 covered_by_history，避免换成推断基线。items 为 `{work:WorkSummary,action}`，counts 为 `{create_baseline,keep_existing,covered_by_history}`；keep_existing 包括长期导入身份已存在的跳过项。预览总候选最多 10000，超限整体拒绝，不截断冒充全量。

预览存储源账户数字身份、完整快照指纹、候选 work/revision 与本地历史 revision，15 分钟过期。counts 与分页 items 来自同一预览；不返回账号 token。apply 不接受客户端候选列表或日期，必须带原 preview_id 和 Idempotency-Key：

```json
{"source":"bangumi_baseline","mode":"apply","preview_id":"10000000-0000-4000-8000-000000000001"}
```

已完成同步且账户身份相同才可预览；恢复后未重建基线返回 SYNC_REQUIRED。过期返回 409 PREVIEW_EXPIRED，账户／收藏／历史变动返回 409 PREVIEW_STALE，重新预览。apply 在短事务中再次核对并整体写本地未知日期基线，200 `{import_id,local_result,created,kept,covered}`；途中失败整体回滚。同键成功重读优先于过期检查，长期唯一 `(source,account,work)` 再兜底；不同键重放已用 preview 返回原 import 的 unchanged，不重新导入。预览与应用零远端写，不因过期自动刷新或重试。纯本地丢响应由用户显式提交原 preview_id 与原键取回回执；刷新页面不自动 POST。回执在 JSON／SQLite 恢复后仍可读取，不要求预览仍存在；未应用预览不导出，SQLite 恢复也清除。超过此有界事务规模后另据实调整，不先引入后台队列。

### 错误 DTO 与恢复

沿现有 `{error:{code,message,request_id,operation_id:null|UUID}}`，可恢复的已落盘操作附 operation_id。错误体不泄漏 provider 原文；operation 的结果才承载分项和已保存历史。无副作用校验错误不创建操作；本地持久化失败不得返回 saved。

| HTTP/code | 条件与调用方处理 |
|---|---|
| 400 AUTH_METHOD_CONFLICT；401 AUTH_REQUIRED；403 CSRF_REJECTED | 沿现有认证；未授权请求零业务写入 |
| 404 NOT_FOUND | work/run/record/preview 不存在；不可静默新建 |
| 409 REVISION_CONFLICT / STATE_CHANGED / BUSY / IDEMPOTENCY_CONFLICT / HISTORY_CONFLICT | 旧版本、远端变化、未决／冲突动作或请求键冲突；保留草稿后读取现状，不重放 |
| 409 PREVIEW_EXPIRED / PREVIEW_STALE / SYNC_REQUIRED | 重新预览或完成身份一致的同步；不自动应用新候选 |
| 422 VALIDATION_ERROR / EPISODE_MISMATCH / RUN_MISMATCH / HISTORY_LIMIT_EXCEEDED | 非法时间／状态／分页、跨 work、批次或预览超限；整次本地事务不改，输入文本仅作文本 |
| 429 RATE_LIMITED | 共享冷却，返回 Retry-After；已存本地事实可查 operation，不重复创建 |
| 502 INCONSISTENT_SCAN / UPSTREAM_UNAVAILABLE / EPISODE_SIDE_EFFECT | 不完整章节／不可读／意外改五态；保旧或实际确认快照，停止问题路径 |
| 503 NOT_CONFIGURED / PROVIDER_AUTH_FAILED / IDENTITY_CHANGED / STORAGE_UNAVAILABLE | 本地查询／sync_episode=false 的手动保存不依赖 provider；只有本地存储失败才能阻止其入账 |

例如跨作品集引用返回 `{"error":{"code":"EPISODE_MISMATCH","message":"所选章节不属于这部作品。","request_id":"synthetic-request","operation_id":null}}`；远端丢响应应返回 202 operation 而非此错误。H01–H04 将上述目标落实为 Pydantic／生成 OpenAPI／前端类型与行为测试，不另维护手写完整 OpenAPI。

### H03 体验重设计的只读摘要

GET `/timeline/calendar?from_date=YYYY-MM-DD&to_date=YYYY-MM-DD&timezone=IANA`：含边界、最多 366 天，返回 `{from_date,to_date,timezone,days:[{date,record_count,work_count}]}`。只聚合未撤销记录及基线中的 exact/day；exact 按指定时区落日，day 保留字面日期。month/year/range/unknown 不造活动日。record_count 是逻辑历史项数，不是刷数／集数；work_count 同日去重。与 timeline 一样受业务认证保护，只读本地，不随分页访问上游。

watching 的 run_progress 为 `[{run_id,completed_episode_count}]`，按有效 episode_completed 的章节 ID 去重，零记录轮次可不列出；不使用最大集号、旧快照或重复单集次数作为进度。无新存储／导出字段。

## 条目关联任务

`GET /api/v1/association-jobs` 返回两个任务的状态、最近运行及成功时间。`PUT /api/v1/association-jobs/{kind}` 设置运行间隔（天），TMDB 可单独启用官方搜索。`POST /api/v1/association-jobs/{kind}/run` 立即运行并返回 202。可选的官方搜索建议从 `GET /api/v1/association-jobs/tmdb/suggestions` 读取，选中后复用作品的 TMDB 修正接口。任务接口沿用 session/CSRF 或独立 Agent 认证。
