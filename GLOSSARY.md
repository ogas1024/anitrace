# AniTrace

极简、零社区噪音、毫秒级响应的个人 Bangumi 追番前端与 Emby 媒体库联动工具。

## Language

### 作品与收藏

**Work（作品）**:
对应唯一 Bangumi 动画条目（`bangumi_subject_id`，`subject_type=2`）的本地核心实体，缓存标题、海报、放送日期、简介、集数与当前收藏状态。
_Avoid_: Anime, Subject（仅用于指代 Bangumi 上游 DTO）, Entry, Item

**CollectionStatus（收藏状态）**:
Bangumi 五态收藏枚举：`wish`（想看）、`watching`（在看）、`completed`（看过）、`on_hold`（搁置）、`dropped`（抛弃）；未收藏用 `status = null` 表示，不造第六种状态。
_Avoid_: WatchState, State, Category

**Episode（章节）**:
归属于某部 **Work** 的 Bangumi 章节缓存（正篇 `type=0`、SP `type=1` 等），保存上游 `bangumi_episode_id`、`sort` 编号、标题、放送日期与本地/云端已看状态（`uncollected` / `wish` / `completed` / `dropped`）。
_Avoid_: Chapter（仅用于中文口语）, Video

### 观看足迹

**Footprint（观看足迹）**:
一条极简、扁平的个人观看事件记录（`kind` 为 `episode_watched` 或 `work_completed`），记录「某天看了某部作品的哪集或看完了整部」及来源（`web` / `emby` / `manual`）。日常操作时无感自动写入，展示层按「日期 + 作品」自动折叠聚合，用于回顾与年度总结。
_Avoid_: WatchRun, WatchRecord, WatchHistory, TimelineEvent, AuditLog

### 资源来源

**ResourceNote（资源备注）**:
附属于单个 **Work** 的当前本地资源说明，包含来源页面 URL、原始发布标题、确认后的 **ResourceTags** 与自由文本备注；仅描述当前版本，不做换版历史，且人工修正永不被自动解析覆盖。
_Avoid_: Torrent, Download, SourceItem

**ResourceTags（资源标签）**:
从发布标题解析或人工修正的 8 项结构化资源属性：`release_groups`（发布组）、`resolution`（分辨率）、`source`（片源）、`video_codec`（视频编码）、`video_bit_depth`（位深）、`audio_codecs`（音频编码）、`subtitle_languages`（字幕语言）、`subtitle_types`（字幕封装）。属于资源元数据，绝不同步到 Bangumi 个人标签。
_Avoid_: Tag（避免与 Bangumi 标签混淆）, MediaInfo

### Emby 联动

**EmbyItem（Emby 媒体快照）**:
从已授权 Emby 媒体库同步到本地 SQLite 的只读媒体节点（`Movie`、`Series`、`Season`、`Episode`），保存服务器内 ID、父子归属、TMDB ID、季号/集号与实际可用性标记，用于毫秒级本地筛选与离线匹配。
_Avoid_: MediaFile, LibraryEntry

**MediaBinding（媒体绑定）**:
**Work** 与 Emby 具体电影或具体季（可选连续集范围 `episode_start..episode_end`，含 `Season 00` Specials）之间的持久化关联，标记来源为 `auto` 或 `manual`。确认绑定后自动推算单集对应关系，无需手工逐集映射。
_Avoid_: Mapping, Link, Association

**MediaStatus（入库状态）**:
面向追番与媒体库维护的 4 态派生结果：`in_library`（已入库，有实际匹配媒体）、`missing`（未入库，Emby 同步正常且无匹配媒体）、`ambiguous`（待确认，命中多个歧义候选）、`unknown`（未知，Emby 未配置或同步异常）。
_Avoid_: Present, Absent, Unlinked

### 异步调度与接入

**Job（异步任务）**:
持久化在 SQLite `jobs` 表中的后台工作单元，由进程内 **Worker Queue** 消费执行（如 `bangumi_write`、`bangumi_sync`、`emby_sync`、`emby_watch_poll`），支持同目标合并去重、指数退避重试与重启恢复。
_Avoid_: Operation, WatchIntent, Task

**OutboundProxy（出站代理）**:
在设置中统一配置并 AES-256-GCM 加密存库的 HTTP/SOCKS5 代理地址，按服务开关分流（Bangumi / 资源站 / TMDB），Emby 始终直连内网。
_Avoid_: EnvProxy, UpstreamProxy

**APIToken（API 令牌）**:
面向本机 CLI、MCP 客户端或外部 Agent 签发的独立 Bearer 令牌，区分 `read_only` 与 `read_write` 两档权限，仅存哈希，可随时单独吊销。
_Avoid_: AgentSecret, SessionToken
