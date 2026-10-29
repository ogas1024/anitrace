# H05：Emby 观看联动

本文定义可选的 Emby 观看辅助。页面手动记录和 Bangumi 主流程不依赖它。是否已配置、真实通知兼容性与验收范围见 [STATUS](../STATUS.md)，本地合成通过不能推断真实自动采集已经启用。

## 使用路径

1. 通过部署配置指定 Emby 服务器 ID 和唯一观看用户；凭据仍只在后端。设置的「接收我的播放记录」「可靠完成自动记入历史」「自动同步新完成的 Bangumi 集状态」初始均关闭，分别显式开启。服务器、用户、连接或库范围改变后，开关失效并显示关闭，旧资料保留。
2. 作品详情先关联电影或具体季，再展开「Emby 章节对应」。此入口仅用于旧记录导入与自动播放识别；自动媒体关联不自动生成章节观看映射。从已确认范围选择具体媒体，人工选择 Bangumi 章节；支持分季偏移、特别篇和合并文件多选。电影对应整部，不虚构章节；不按名称、集号或列表位置推断。解除映射只停止未来采集，即使媒体离线也可解除。
3. 设置展开「旧记录与待确认播放」，预览已明确映射的 Emby 已看摘要。确认加入待确认列表后，逐项确认完整看过、关联已有同次记录或忽略。只有 Played 的摘要不证明完整播放，PlayCount 不生成多次记录，LastPlayedDate 不当作完成日期；确认默认日期未知，之后可以在作品中补日期。
4. 已启用时，满足覆盖规则的播放自动入账；弱证据才待确认。自动记录与手动记录可在相同时间线中修正／撤销。正文和片名按文本展示，不保存路径、播放 URL 或原始 payload。

设置将「Emby 观看辅助」分成「自动记录播放」和「旧记录与待确认播放」，自动通知开关按需展开。`GET /emby/watching` 的 `mapped_media` 为当前指定服务器／用户保存的启用映射数，不等于实际已看媒体数。未配置时明确提示身份；无映射时，旧记录预览返回 409 `MAPPING_REQUIRED` 且不请求 Emby，页面禁用预览并给出作品入口步骤。已有映射但上游读取失败时返回错误，不能显示 0；成功后 `checked_media` 表示核对范围，`total=0` 仅表示这些对应媒体无 Played 标记。查询后续预览页仍只读本地冻结内容。

## 接收与协议边界

2026-10-28 查阅的 [官方 Webhooks 说明](https://emby.media/support/articles/Webhooks.html) 只说明通知能力，没有提供完整的请求 Schema、自定义 header 支持或重试保证。[Playback Check-ins](https://dev.emby.media/doc/restapi/Playback-Check-ins.html) 说明播放器向服务器报告播放，不能据此断言 Webhook 一定转发进度或会话 ID。[指定用户条目接口](https://dev.emby.media/reference/RestAPI/UserLibraryService/getUsersByUseridItemsById.html) 用于只读核对用户可见媒体和摘要。没有将其它系统的完成通知当作 Emby 官方保证。

本轮固定的是 **AniTrace 接收适配契约**，不是服务器抓包：JSON 的 `Event/Server.Id/User.Id/Item.Id` 必须存在；事件只接受 `playback.start/progress/pause/unpause/stop`。`Date`、`PlaybackInfo.PlaySessionId/PositionTicks/IsPaused`、`Item.RunTimeTicks` 可选；缺必要完成证据只待确认。合成 fixture 见 [接收样本](../contracts/emby-watching.fixture.json)。实际发送字段不同，应按取得的脱敏样本调整单个适配边界和回归，不能声称当前版本已经直连所有 Emby 服务器。

- `POST /api/v1/integrations/emby/events`：独立 `X-AniTrace-Emby-Secret`，不接受 session、普通 Bearer 或 URL query 替代。要求 `application/json`，最多 64 KiB；默认无秘密则关闭。无效认证 401，身份范围不符 403，关闭采集 409，大包 413，非法内容 415/422，存储失败 503。
- 鉴权先于读取 body；仅持久化规范化白名单字段，提交去重依据后才返回 202 `{accepted,evidence_id,duplicate}`。202 仅表示收到证据，不表示观看完成或远端同步成功。未知字段丢弃，payload URL 不发起请求。
- 来源秘密应为独立随机值，至少 43 个 ASCII 字符，通过 `ANITRACE_EMBY_WEBHOOK_SECRET_FILE` 提供。不得复用 Emby key、Agent token 或 Bangumi token。生产须先验证发送端确能安全附带 header；如需代理注入，须另行授权和验证，禁止改为匿名或 URL token。本轮未配置代理或真实 Webhook。

## 完成判定 v1

工程默认是保守的采样覆盖规则，不把单个已看标记或终点位置当作完整观看：

- 同服务器、用户、媒体、明确映射版本与稳定播放会话；有发生时间、片长和开始／进度／停止样本，至少 3 点。只在停止事件决定完成。
- 时间归一化为 UTC 再排序，位置按 Emby ticks 换算。相邻样本间隔须在 0–90 秒，未暂停，正向位置变化不超过实际间隔的 1.25 倍加 2 秒容差，才计入已观察区间。长时间离线、暂停和大幅拖动不补造覆盖。
- 合并有效区间；至少 5 分钟的媒体，从开头 120 秒内覆盖到结尾 30 秒内，未覆盖总量最多 `min(180 秒, 片长/5)`。这是有边界的 OP/ED 容差，不宣称“到达 90% 即看完”。短片和缺字段保守待确认。允许同会话的跨夜暂停／跨设备接力；缺少稳定关联身份时不猜跨会话是同次观看。
- 乱序的停止先待确认；后来补齐的有效进度可重新评估尚未处理的弱证据。忽略、已关联或已记录的不重开。合并文件只有整体完整证据才生成全部明确章节；部分播放不猜完成子集。

来源身份由规范化字段哈希去重，完整播放的会话再去重。同一天不同真实会话可以各自记录；相同会话的停止重报不多记。人工已有同章／整部记录时先待确认，可明确关联来源；不会仅凭同集同日合并。旧证据保存原映射版本，改映射不改旧日期／章节；旧版未处理证据不套用新版映射。

集记录按发生时间落入唯一、日期明确的轮次；歧义待确认，无轮次则独立保存。接收时间不冒充观看时间。未完成的单章播放可更新 Emby 来源的续看锚点，忽略乱序旧位置，不覆盖人工锚点；合并文件不猜章节位置。

电影自动完成可加入本地历史，但不改变条目五态、不结束用户轮次。有明确所属轮次时保存非终结观察；之后用户确认整部看完，唯一同轮电影观察被复用，原观看日期保留，不再加一刷。多条疑难观察可通过已有记录关联处理。

## 业务 API 和预算

业务入口均使用既有 session+CSRF／Agent Bearer，与来源认证分离；准确 DTO 由受认证 OpenAPI 生成。

| 路由（省略 `/api/v1`） | 行为 |
|---|---|
| `GET/PUT /emby/watching` | 读状态／按 expected_revision 保存三个开关；只回配置布尔值和最近接收时间 |
| `GET /works/{id}/emby-watch-items` | 显式读取已确认电影／季范围的媒体候选，不猜章映射 |
| `GET/PUT /works/{id}/emby-watch-mappings` | 读映射／保存单个媒体的明确章节与 revision；active=false 可离线解除 |
| `GET /emby/evidence` | 本地分页，state、work_id、limit≤100、offset；默认待确认 |
| `GET /emby/evidence/{id}/records` | 本地列出最多 100 条可关联的相同作品／章节记录 |
| `POST /emby/evidence/{id}/resolve` | expected_revision＋confirm/ignore/link；link 提供明确 record_ids；confirm 可提供 WatchTime，默认未知 |
| `POST /history/imports` | source=emby＋preview/apply；apply 必须有请求键并引用原 preview_id |
| `GET /history/imports/{preview_id}` | 本地冻结预览分页，默认 24 项，不重新联网 |

最多 500 个启用的媒体映射，每文件最多 100 章；导入预览同样有上限，45 秒检查预算外加当前有界 provider 调用的结束时间，未完整核对不发布部分结果。预览合并服务器／库上下文和相同父目标核验，只有明确映射的媒体才读取指定用户摘要；不扫全库。停止事件只核对指定用户媒体和最多 20 个已确认父目标；开始／暂停／心跳零上游请求。单会话评估最多 4000 点，超过待确认；最多 1000 条待处理证据，过载 503。

预览 15 分钟；配置／映射／关联改变使预览失效。apply 是短事务，整体生成待确认证据，永久按来源身份抑制重复导入；请求键与其它历史／收藏写入共享冲突保护。同键取回回执，不同键重读已用预览返回 unchanged；回执随 v2 恢复。GET 和页面刷新不会发 POST。

仅新收到并确认可靠完成的集记录，在两个自动开关都启用时调用既有 H02 最小章节写入；本地事实先提交，远端单独报告 operation/error。初次导入、手动疑难确认和重启恢复零自动远端写。发送前持久化一次性领取，结果不明只读确认，不重放；未发送／未同步需用户之后显式同步。整部状态副作用沿用 H02 熔断。

## 数据与恢复

迁移 [0008](../../backend/migrations/versions/0008_emby_watching.py) 添加映射、证据、开关、预览和应用回执；续看锚点增加来源，历史来源允许 emby。电影观察可显式标为不结束轮次；旧记录保持原义。迁移固定 DDL，不导入未来 ORM 定义。

v2 增加 `emby_mappings/emby_evidence/emby_requests`，记录原映射快照、关联记录、去重／忽略／撤销依据及远端结果，旧 v1／v2 缺字段仍可读。导出不包含秘密、原始通知、采集开关或未应用预览。JSON／SQLite 恢复保留资料，清预览并关闭采集；中断证据进入待确认，恢复不自动写远端。既有人工日期／集映射修正不被覆盖，撤销记录保留来源关系，重复通知不复活误记。

实际证据、检查结果及限制见 [H05 自审](../reviews/h05-emby-watching-2026-10-28.md)。
