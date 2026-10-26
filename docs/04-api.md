# REST API 契约

这里定义的是 AniTrace `/api/v1`，同时供 Web、用户自己的 Agent 和脚本调用，不是 Bangumi API。调用者不能依赖外部 DTO。后端通过 FastAPI 自动生成 OpenAPI，对照本文验收；不再手写第二份完整 schema。Agent 的最小接入与流程示例见 [Agent REST API](09-agent-api.md)。

**本文含现有第一版契约和第 7 节新增观看记录目标，后者尚未实现。** 现行可运行范围见 [范例](10-reference.md) 与 [STATUS](STATUS.md)；不要据路由表假定正式认证/同步已经可用。

## 1. 通用约定

- JSON UTF-8；字段 snake_case；精确时间为 UTC RFC3339 或 null；新增 WatchTime 的粗日期见第 7 节。ID：work/binding/operation 为 UUID，Bangumi ID 为正整数，Emby/TMDB ID 为字符串。
- 成功返回具体对象；分页为 `items,total,limit,offset`。参数默认 limit=24、范围 1–100，offset>=0；非法值 422。
- 错误统一为 `{"error":{"code":"...","message":"...","request_id":"...","operation_id":null}}`；验证错误也归一。不得把上游原文、token 或堆栈返回浏览器。
- 除 login 和 health 外均需认证；新阶段专用 Emby Webhook 使用独立来源认证，不能变成匿名业务入口，见第 7 节。Web 使用 session，写请求检查 Origin + CSRF，login 也检查 Origin；Agent 使用独立的 AniTrace Bearer Token，不要求浏览器 CSRF。两种凭据同时出现拒绝为 400 `AUTH_METHOD_CONFLICT`；无效 Bearer 不回退到 cookie。auth 路由仅供浏览器，其余普通业务路由可用任一认证方式；Emby events 是前述独立认证例外。
- Web cookie 名为 `anitrace_session`，CSRF 请求头为 `X-CSRF-Token`；登录/session 返回的 CSRF 值仅放前端内存，同源请求携带 cookie。具体有效期、Origin、撤销与开发 HTTP 例外见 [运维认证规则](07-operations.md)。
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
| `GET /collections` | `status` 五态必填，`q` 可选，仅过滤本地名称；`media=all/present/absent` 默认 all；分页 | `WorkCard` 分页，仅 collection.present=true；先筛选再分页 |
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
| `GET /preferences` | 无 | `{show_ratings:boolean}` |
| `PATCH /preferences` | `{show_ratings:boolean}` | 保存并返回偏好；拒绝未知字段 |
| `GET /integrations` | 无 | `IntegrationStatus[]`，见下；无 token/URL/密码 |
| `POST /sync/bangumi` | 空对象 | 202 `Operation`；已有任务返回同一个 ID |
| `POST /sync/emby` | 空对象 | 同上；未配置 503 |
| `GET /operations/by-request-key/{request_key}` | 幂等键 UUID | 200 `Operation`；仅查询本地已记录操作，不发外部写入；未知键 404 |
| `GET /operations/{id}` | UUID | `Operation`；读取本身不再次写上游 |
| `GET /export` | 无 | JSON 附件，符合 export-v1 schema；Cache-Control: no-store |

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

资源与绑定 PUT 是全量替换当前值，不是追加历史。第一版本地编辑采用最后写入生效，不新增 revision 字段；它们是独立事务，不宣称两个请求一起原子提交。Agent 更新前读取当前内容，遇部分失败应报告并读取现状后处理。收藏写入则继续使用已有 expected_revision 和幂等规则。

来源 URL 必须是有主机名的完整 HTTP(S) 地址，不含账号密码、空白、控制字符或反斜杠；协议名保存为小写，其他 URL 文本不改写。null 表示清空，空字符串不是有效 URL；浏览器把空输入转换为 null。资源 PUT 只验证和保存，不访问来源网站。

`source_title` 可空，非空时不能全为空白，最长 1000。`tags` 拒绝未知字段和未知枚举，数组元素非空且唯一；发布组最多 8 个，每个最长 100。空对象补齐所有空值，GET 始终输出完整 tags；省略 source_title/tags 不保留旧值。inspect 按站点读取器验证资源 URL（当前自动读取只实现 dmhy），或接收任意来源的 1–1000 字符非空白标题；不使用 work ID，也不创建数据库记录。读取失败 502，允许直接保存链接或手动输入标题。见 [完整解析与交互规则](11-resource-tags.md)。

### 派生外链与示范边界

外链由后端根据真实 subject ID、已确认的 TMDB 类型/季及经过核对的 Emby 浏览器路由组装。Emby 项目链接逐绑定检查，只在该目标新鲜 present 时返回，缺已核对的浏览器对象模板/关系则空数组；不把 API key、用户凭据或私有 API 路径放进 URL。该派生字段不改变导出格式。收藏筛选的 total 是筛选后的数量；unknown/unlinked/stale 不命中 present/absent。正式 Bangumi 搜索保持上游分页契约，不能把单页过滤后的数量当全局 total。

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
2. 找到操作则按 ID 查询，succeeded 时重新读 work；uncertain 按既有只读确认策略等待或手动同步，不再 PUT。
3. 404 仅代表当前未查到记录，可能原请求仍在到达/处理中；不是立即重发的许可。短暂有界查询后仍无记录则显示“未找到请求记录，请刷新状态后确认”，保留请求键供排查。
4. 原请求未记录时不自动补发。用户显式决定再次修改后使用新操作，仍必须经过服务端远端预检和同 work 未决检查；已到目标则只确认，不做冗余写入。

上述两种 GET 操作查询都只读本地；后台确认或显式 `/sync/bangumi` 可以读取远端，不得重发原写请求。

| Operation 状态 | 解释与恢复 |
|---|---|
| queued/running | 当前进程正在处理；不是离线修改队列，查询不会启动另一份任务 |
| uncertain | 写结果未确认；可有限读回，仍不可读则保持未决并阻止该 work 新写入 |
| succeeded | 已确认目标状态（或同步任务完整结束）；客户端重新读取最终 work |
| failed | 已明确拒绝、任务中断，或读回未确认目标；保留具体脱敏错误，不把任务成功等同媒体存在 |

重启时未结束的 collection_write 转 uncertain；中断的只读同步转 failed 并保留上次完整快照，后续可以重新开始完整扫描。读回为其他状态时将收藏快照更新为远端值，操作标 failed/STATE_CHANGED，允许用户在看到新状态后选择下一步。每个新显式收藏操作首次确认成功时推进 `revision`（包括只确认已在目标的 no-op），用来使更旧的页面意图失效；同 key 重读结果不重复推进。只读同步/预检仅在 present/status 变化时推进，单纯更新时间不推进；任何恢复结果都不能回滚 revision。

同 key 结果重放仍遵守 HTTP 语义：已确认成功为 200；正在执行或未决为 202；已确定失败重放记录的错误状态码/错误体，不以 200 包装 failed。持久化结果须包含足够信息重建该响应。

操作确认时的快照和记录结果不是永久当前状态；后来其他操作可能已改变收藏。幂等重读返回原操作结果，调用方再读 work 获取最新状态。操作查询不存在列表式 `GET /operations`，不要自行增加全量操作管理后台。

## 6. 契约检查

前端类型不能含外部 token 或 Emby 原始路径。自动化应覆盖枚举、null、分页边界、资源清空、幂等、202 确认、409 新旧版本冲突。数据库/JSON 导入恢复不对公网提供接口：使用离线 CLI，见运维文档。

Agent 可通过已有同步接口刷新并查询 Operation；202 只代表受理，Operation succeeded 只代表检查完成，最终入库状态必须重读 work。完整链条的收集/整理/STRM 动作不在 AniTrace 第一版 API 内。

## 7. 观看记录 API 目标（尚未实现）

以下是新阶段的接口责任与工程默认路由，不是当前 OpenAPI。页面操作与本地历史是核心；Emby events、来源 emby 的历史导入与映射／证据处理属于可选 H05，缺少这些端点或配置不阻塞核心。H00 在实现前固定核心请求／响应 DTO 与示例，后续由 FastAPI 自动生成机器契约；不得让调用者猜输入。已有第 1–6 节契约保持可用，不悄悄改变普通 collection PUT 为历史写入。

### 数据与输出

- WatchTime 使用 [02](02-architecture-data.md) 的判别结构，不能用一个 nullable timestamp 丢失年份／范围语义。记录含 id/work_id/run_id?/episode_id?/kind/watch_time/recorded_at/source/revision/retracted；kind 区分 started/paused/resumed/abandoned、episode_completed、work_completed；前四类由明确观看动作产生，外部快照变化不伪造它们；来源输出脱敏，不透传 Emby 原始对象。
- 本地记录写入返回明确的 `local_result` 与可空的 `remote_operation_id`；前者可为 saved/unchanged，远端结果通过操作查询给出。整体 201/200 只证明本地保存；UI 必须分别呈现同步结果，不能解释为 Bangumi 成功。
- 组合观看动作返回意图 ID、可空的轮次／记录 ID、operation_id 与已确认 collection；202 仍表示远端未确认。开始／再次观看的 draft 不算已激活；完成事实可已保存而远端未确认，见 [19](19-watching-history.md)。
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
| `POST /history/imports` | 来源 bangumi_baseline/emby、preview/apply、apply 引用预览标识；有界后台只读来源并本地去重导入；绝不自动写远端 |
| `POST /integrations/emby/events` | 独立来源鉴权；校验、去重、持久化规范化事件；受理不等于生成观看记录，禁止使用普通业务 API 的全权限凭据 |

H00 需补齐的核心契约：章节内部状态枚举与官方 type 的映射、单批输入上限、timeline 分组分页规则、BGM 基线预览标识过期规则、手动集写回选项、时间过滤示例及完整错误 DTO。Emby 映射人工确认、疑难证据处理、自动记录／自动写回开关在可选 H05 开始时再固定。它们是编码前的任务交付物，不能留到 UI 各自猜；本文不虚构尚未定稿的机器 schema。

### 分页、认证与异常

- timeline 工程默认分页的是逻辑记录，total 是过滤后记录数；分组仅展示，同一天跨页时 UI 合并，不能把单页分组数冒充全局 total。unknown 分组独立查询；同条件按 02 的时间／UUID 稳定排序。无日期过滤的默认视图为已知时间，另提供未知数量与入口。
- 所有历史查询／编辑／导入都沿用 session+CSRF 或 Agent Bearer；新增路由必须回归未认证、混合凭据、旧 revision、跨作品引用、恶意文本与错误分页。外部输入不是指令。
- Emby events 只有独立配置的来源认证可调用，不接受 cookie／普通 Agent Bearer 替代；默认关闭。来源认证失败 401，非法 payload 422，存储不可用 503；重复事件响应受理但不重复处理。上游完整鉴权方案确定前不得启用生产接收。
- 自动记录、手动记录和本地修正可在 Bangumi 故障时保留；普通状态／章节写回仍遵守现有同步身份基线、锁、预检、204、202、409 和 no-replay 规则。
- 批量章节写入若部分确认，逐目标保留已确认／未确认结果，不再发整批；结果未知只读确认。手动重试是新显式差异操作，不是复用旧请求重放。
- 记录同步回流只更新快照／操作结果，不新增观看历史。首次导入／恢复不触发写回；从备份恢复的未决组合意图只读核实后落本地一次。
