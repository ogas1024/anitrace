# 架构与数据

## 1. 选定的技术基线

这些是当前一轮的工程默认，不是长期架构承诺；执行者先按它们交付，避免无目的选型。未来用户需求变化时可以整体换栈、重写服务或重构数据，不受本表限制；当前实现若发现可复现的兼容问题也可以据实调整。

| 层 | 基线 | 原因 |
|---|---|---|
| 前端 | TypeScript、React、Vite、React Router、TanStack Query | SPA 无 SEO/SSR 需求，页面路由和服务端数据状态有明确边界 |
| 样式 | 普通 CSS/CSS Modules、CSS 变量 | 简洁卡片，无需引入大型主题系统 |
| 后端 | Python、FastAPI、Pydantic、httpx | 明确请求模型、生成 OpenAPI、易写外部服务替身 |
| 数据 | SQLite、SQLAlchemy、Alembic | 单用户单进程足够；迁移不能靠重建数据库 |
| 工具 | uv、pnpm；运行时由 mise 管理 | 遵守用户现有约定 |
| 验证 | pytest/httpx mock、Vitest、Playwright | 业务边界和少量端到端流程 |
| 部署 | 多阶段 Docker 构建，一个运行容器 | Node 只用于构建前端，后端同时提供静态资源和 API |

现有示范已固定经过验证的运行时版本与依赖 lockfile。后续实现先沿用；出现具体兼容问题或功能需要时再调整，并重新验证。不要为选“最新版本”推翻方案，不使用浮动 `latest` 作为可复现交付。当前命令见 README；正式认证、初始化与部署命令随对应阶段补齐。

```mermaid
flowchart LR
    Browser[浏览器] --> Caddy[Ten0 Caddy HTTPS]
    Caddy --> App[Ten0 AniTrace 静态前端与 API]
    App --> DB[(SQLite 持久化卷)]
    App --> BGM[Bangumi API]
    App --> Emby[Emby 只读 API]
    Lite[115lite 整理与 STRM] --> Emby
```

开发时 Vite 将 `/api` 代理到后端，生产同源。前后端分离指 API 和代码边界，不要求两个公网域名或多个部署服务。SPA fallback 不得吞掉 API 的 404 或把登录 HTML 当 JSON 返回。用户自己的 Agent 通过同一 REST API 调用，新增一个独立 Bearer token 认证入口即可，不另建 Agent 服务层、数据库表或编排系统。

## 2. 目录与边界

```text
frontend/src/
  api/          # AniTrace API 客户端，不能直接访问带凭据的外部 API
  pages/
  components/
backend/
  app/
    api/        # HTTP 输入输出、认证依赖
    services/   # 收藏、同步、媒体匹配、导出用例
    providers/  # bangumi.py、emby.py，外部格式转换
    db/         # 模型、会话、查询
    auth/       # 单用户认证和会话
    main.py
  migrations/
  tests/
docs/
```

不用为未来平台先造通用基类树。业务用内部状态枚举和稳定 work UUID，Bangumi 的数字状态仅在适配器转换。外部请求不得散落在路由或前端。数据库事务内不等待 HTTP；外部读取完成后短事务提交。

## 3. 数据归属

| 数据 | 权威来源 | 本地角色 | 是否主动写远端 |
|---|---|---|---|
| 条目名称、简介、海报、评分、排名 | Bangumi | 缓存 | 否 |
| 五种收藏状态、是否仍收藏 | Bangumi | 已确认快照 | 仅用户显式改状态时 |
| 当前来源 URL、原始标题、确认标签、备注 | AniTrace | 长期数据；解析建议不是文件检测事实 | 否 |
| 已确认媒体关联 | AniTrace | 长期数据 | 否 |
| Emby 当前资源是否存在 | Emby | 可过期观察结果 | 否 |
| 界面偏好 | AniTrace | 长期数据 | 否 |
| 登录会话、未确认请求记录 | AniTrace | 运维状态 | 否 |

## 4. 最小数据模型

字段名是逻辑契约，允许有实现辅助字段。现有精确时间存 UTC RFC3339，UI 按浏览器时区显示；新增观看时间的非精确日期按第 7 节保存，不能强转时间戳。不要把远端收藏更新时间当“看完日期”。

| 实体 | 关键字段与约束 |
|---|---|
| `works` | `id` UUID 主键；`bangumi_subject_id` 正整数唯一；缓存 `name/name_cn/image_url/summary/air_date/score/rank`；`metadata_checked_at`；`created_at` |
| `collection_snapshots` | `work_id` 唯一外键；`status` 五枚举或 null；`present`；`confirmed_at`；`revision` 递增；`missing_runs`；`first_collected_locally_at` |
| `resource_notes` | `work_id` 唯一外键；`source_url` 可空 http/https URL；`note` 最长 2000；`source_title` 可空、最长 1000；`tags` 为有限结构的 JSON；`updated_at`。更新覆盖当前值，不建版本表；[标签规则](resource-tags.md) |
| `media_bindings` | UUID；`work_id`；Emby 服务器身份；`item_id` 可空；`kind=movie/season`；`tmdb_id` 可空字符串；`season_number` 可空；`episode_start/end` 成对可空；`confirmed_at` |
| `media_observations` | 每 binding 的当前 `present/absent/unknown`、上次确认 `last_known_state/checked_at`、`attempted_at`、简短原因和配置指纹；仅成功读取能更新确认结果/时间，失败保留 last-known |
| `preferences` | 单行 `show_ratings`，默认 false |
| `provider_state` | 单个 Bangumi 数字用户 ID 与单个 Emby 服务器 ID、配置指纹（不含机密）、最近尝试/成功时间、错误类型 |
| `operations` | UUID；kind；请求键唯一、work ID、目标 status、expected_revision 及 payload hash；`queued/running/succeeded/failed/uncertain`；时间、脱敏结果。写请求日志只为去重和确认，不是离线写队列 |
| `sessions` | 随机会话 ID 的哈希、账号、创建和到期时间；不能保存明文密码 |

业务状态枚举为 `wish/watching/completed/on_hold/dropped`。没有收藏用 `present=false,status=null`，不是第六种状态。外键启用；来源和关联不能因一次收藏消失而级联删除。

`media_bindings.tmdb_id`：movie 是 TMDB movie ID，season 是 TMDB TV series ID，须配 `season_number`；禁止把 TMDB season ID 填入。一个 work 可关联多个季/范围，一个季可被不同 work 以不同范围关联。范围为闭区间且起点不大于终点；第 0 季和第 0 集合法。

一份来源说明描述“当前这套资源”，与多个媒体目标不是多版本关系。Emby 当前存在无法证明来源链接仍匹配实际文件；用户换版后负责更新来源，系统不假装自动核验版本。

详情导航链接由外部 ID、确认绑定与浏览器访问配置派生，不单独建表或加入导出。来源链接复用当前 resource.source_url；媒体墙过滤使用观察状态，过期与未知不算 absent。

## 5. 并发与持久化

- 后端第一版只运行一个 worker。全量收藏扫描在锁外逐页读取，在锁内一次发布。扫描期间发生写入或操作核对时，丢弃整批并最多重新扫描一次，连续冲突保留上次完整快照。前台写入与确认共用一把锁，短时竞争最多等待两秒，同部未决操作仍需先核对。Emby 使用独立锁。
- 同步先完整拉取到暂存集合，通过校验后原子更新；不能边翻页边把旧数据标记删除。
- UI 提交 `expected_revision`。过期本地版本返回 409，让页面刷新；这只防本地旧页面，不能声称阻止 Bangumi 其他客户端的并发改动。
- SQLite 开启外键、WAL 和合理 busy timeout；迁移独立执行后才启动服务。写锁短持有。
- 状态写入与定时同步不互相用旧缓存覆盖。重复浏览器提交使用幂等键；规则见 API 文档。
- 恢复后未结束的写操作标记 `uncertain`，只读确认，不自动再次发送。

## 6. 重构边界

**整个项目随时可能完全重做是开发前提，不只是局部模块或代码优化。** 数据结构、领域概念、业务语义与规则、交互流程和 UI/UX 均可重新设计；前后端、语言与框架、认证、外部平台、API、数据库和导出格式也可整体替换。现有实现、模型和体验都没有必须保留的地位；不要求未来改造围绕第一版架构，或仅在已有流程上修补。

需要负责的是用户选择保留的资料，以及可验证的迁移／恢复能力，不是永久延续旧模型、旧数据语义、旧表名、字段名、UUID 或 JSON 形状。新业务概念可以替换旧概念；重构时说明存量资料如何转换、映射或独立归档，不能把原记录悄悄解释为另一种事实，也不能未经授权丢弃。无法映射的资料可保留为可读取的原始归档，不要求新模型为它长期保留兼容字段。保留范围与语义变更按用户的新需求确定。

当前发布的 API 与导出格式保证这一版工具能够协作；未来可换接口／格式并迁移调用者。无需永久运行旧 API、维持旧行为，或让新数据库模拟旧表；用转换、归档与恢复验证存量资料的处理结果。备份负责恢复旧版本，跨实现迁移不能只以能打开旧库或保持相同行数证明。

外部 Agent 使用 API 后也遵守这一边界：同一版本不悄悄改变语义，破坏性变更换版本或同时迁移调用者；这不限制内部整体重写。第一版无需实现版本协商或能力发现服务。

开发时采取以下具体约束：

- 页面通过应用 API 访问数据，不依赖数据库或外部平台的原始响应。
- 平台访问、业务规则、持久化和认证分开组织，但不为每个函数建立通用接口。
- 关键验收围绕当轮用户需求及存量资料处理，不锁死旧行为、组件树、内部函数或 SQL 形状。需求或模型变化时同步改写／替换对应契约和测试，旧用例不是新设计的永久门槛；不能只删失败测试掩盖仍然存在的问题。
- 每轮迁移都在副本上验证，并保留可回退的旧数据与对应应用版本；不能用“将来都能重写”为理由省略数据保护。
- 不预先开发插件平台、通用同步引擎或跨所有数据库的抽象层。保持第一版小而清楚，降低整体替换成本。

work UUID 不等于 Bangumi ID；当前外部身份单独保存，未来增加其他平台关联时迁移即可。无需现在支持“没有任何 Bangumi 条目的新作品”。

SQLite 备份负责原样恢复；版本化 JSON 负责跨实现迁移，两者不同。导出包含已取消收藏但仍有本地数据的 work，禁止导出 session、密码哈希、API 凭据、原始响应或日志。导入默认写新数据库，不调用任何外部写 API。契约见 [运维文档](../guides/operations.md)。

## 7. 观看记录扩展目标（分阶段实现）

产品语义以 [观看记录](../product/watching-history.md) 为准。核心记录只依赖 work／Bangumi 章节身份与本地数据；Emby 身份、映射、事件和媒体绑定均不得成为手动记录的必填项。下表是分阶段逻辑职责，核心表在 H00/H01 固定，Emby 证据／映射在可选 H05 增加，不提前引入通用事件溯源框架。允许日后彻底更换模型，验证语义迁移即可。

2026-10-27 的 H00 开发准备已固定核心协议、请求与约束，见 [API 契约](api.md#8-h00-核心请求与响应准备契约) 和[准备记录](../reviews/h00-history-preparation-2026-10-27.md)。H01 已新增 `0005_watch_history`，实现下述核心表与最小核验章节身份；H02 在 `0006_watching_actions` 新增 `watch_intents`／`episode_snapshots`、收藏轻提示和 provider 的章节写入安全锁，扩展 operations 约束；H04 在 `0007_history_imports` 增加基线导入表；自动采集／映射仍待后续阶段。现用库未升级，证据见[H01 自审](../reviews/h01-history-foundation-2026-10-27.md)。

| 数据 | 最低约束与归属 |
|---|---|
| 章节缓存与收藏快照 | Bangumi episode ID 唯一，所属 subject 匹配 work；保存 type、sort／展示编号、标题及检查时间，sort 可非整数；当前状态与历史分开 |
| 观看基线 | work、来源、曾经看过／粗略或未知时间；不伪造精确次数；重复导入复用 |
| 观看轮次 | UUID、work、revision、开始／结束时间可未知；生命周期 draft/active/paused/ended，结束结果 completed/abandoned/unknown，未结束时结果 null；同 work 最多一个正式未结束轮次，draft 意图不算激活 |
| 观看记录 | UUID、work、可空 run ID、可空 episode ID、kind、观看时间、recorded_at、来源、revision、有效／撤销；区分集完成与作品完成，本地 UUID 是长期身份 |
| 进度锚点／续看位置 | work、可空 run、章节身份、可空位置、来源与观察时间；人工“看到哪里”不生成前面各集日期；重看不复用上轮进度 |
| 章节映射 | 服务器＋媒体身份／版本→work／episode 集合，保存确认依据；支持偏移／SP／一文件多集；当前绑定改动不重解释旧记录 |
| 来源证据与抑制 | 规范化事件身份、服务器／用户、媒体／会话标识（如有）、发生与接收时间、记录关联、人工覆盖／撤销抑制；同次不同来源可关联，重放不复活误记 |
| 同步操作／组合意图 | 扩展 operations 的恢复职责，记录动作、目标集／轮次／记录及独立结果；不是观看时间线或离线写队列 |

active 只在收藏 watching 时作为当前观看展示。官网改搁置／想看使已有当前轮暂停（原因是外部状态变更，不捏造观看节点）；改看过／抛弃／取消收藏可使本轮 ended、结果 unknown，保存外部变更原因，不能据观察时间伪造完成／放弃事实。普通本地五态修改同理。后来明确确认可以补结果和日期；官网恢复搁置轮只继续已有 paused 轮。H01 固定状态转换及不变量测试。

### 观看时间

采用可判别的 `WatchTime`，拒绝互斥字段混用：

| precision | 值 |
|---|---|
| exact | 带时区输入，保存 UTC RFC3339 instant，并保留 IANA timezone |
| day/month/year | value 分别为 YYYY-MM-DD／YYYY-MM／YYYY，保存录入时 IANA timezone，不补日／时分秒 |
| range | from_date/to_date 为有效日期、含两端且起点<=终点，附 timezone；显示为大致范围，不解释为期间每天观看 |
| unknown | 无日期值 |

recorded_at／修正时间是独立的精确 UTC 时间。精确观看按展示时区转换；粗日期保留用户填写的日历意义，不跨时区变成另一日／年。已知时间组在前、未知组单列；已知记录按区间上界倒序，再按下界和稳定 UUID 排序，排序键不能回显成精确日期。日／月／年筛选按区间相交并注明精度，不据此统计精确每日次数；UI/API 使用同一规则。

### 完整性与恢复

- run／record／episode 必须属于同一 work，不能仅信任客户端 ID。迟到事件按发生时间与明确选择归轮，不按接收时的当前轮硬套。
- 新增／修正／撤销以短事务维护 revision、来源关联和派生进度，旧 revision 返回冲突。轮次起止／事件时间允许修改但不能由粗区间排序推断实际先后；已知开始晚于已知结束等矛盾须拒绝或由用户明确修正。撤销唯一完成依据后本轮结果回到 unknown、取消完成计数，不自动重开或改远端状态。一个合并文件可对应多个章节，但不能重复展开。
- 记录创建键／导入身份与已入账来源关联长期唯一；不能因一般操作结果的 24 小时保留期结束就允许重复创建历史。撤销保持这些身份与抑制，JSON 往返也保留；不要把业务去重身份误当可丢弃操作日志。
- 本地经历与远端状态独立确认。组合意图在外部请求前持久化；激活轮次、确认完成有唯一约束，崩溃后只读确认恢复一次，不重写远端。
- 撤销软标记、人工覆盖和必要抑制摘要是需迁移的业务数据；同步不删除历史。禁止持久化完整 Webhook 原文、媒体路径、播放 URL、认证头。
- 仅保留判定、去重、修正和恢复需要的规范化证据；高频进度暂存可有界清理，已入账的必要来源关联／抑制不能随暂存 TTL 消失。
- 版本化导出覆盖基线、轮次、记录、人工锚点、确认映射与最小来源抑制；外部快照和未完成播放位置可重新读取。见 [运维与恢复](../guides/operations.md)。

### H01 首批持久化约束

沿现有 `0004_emby_media` 新增迁移，不改旧 revision。首批模型已实现为 `watch_episodes`（核验后保留的最小身份，不是集状态快照）、`watch_baselines`（每 work 唯一）、`watch_runs`、`watch_records`、`resume_points`、`history_mutations`；表名是工程默认，语义不依赖它们永久存在。

- `watch_runs` 以部分唯一索引限制每 work 最多一个 active/paused 轮；draft 不进入当前轮，也不抢占成功轮次。H02 的组合意图同时受同 work 未决操作限制，避免产生多个可激活 draft。
- record/run/anchor 的 work 关系使用复合唯一键／外键或等效事务内校验；章节引用在已验证的本作品章节集合核验。H01 如需补录集身份，只读调用 03 的协议边界，不发送状态写入。导出保留被记录引用的最小章节身份／名称／类型／sort，即使快照失效仍能解释历史。
- baseline 和 anchor 首次写入的 expected_revision=0；已存在从 1 递增；run/record 创建为 1。每个 `(work, run 或独立观看)` 有独立人工锚点，不能以 NULL 唯一性漏洞创建多个；轮次切换不继承旧锚点。
- `history_mutations` 全局唯一 request key，保存规范化输入摘要及稳定结果关联；涵盖创建、修正、撤销和导入应用，JSON 往返须保留最小去重身份，24 小时后同键仍不重建历史。与普通 Operation 的可清理结果分开；撤销行保留身份和 revision，不硬删除。
- 同一 run 只有一个有效 work_completed 依据；其余重复完成请求返回原依据或冲突，不增加次数。无 run 的两次明确完成可分别记录，不以同集／同日去重。修改关联使其违反此约束时拒绝整次修改。
- 本地写事务覆盖事实、revision、去重身份和派生进度；HTTP 在事务之外。H01 已同期交付完整 v2 导出／v1 读取器／备份恢复；H02 已增加观看组合动作和章节状态快照：意图、事实和创建键同事务落盘，网络在事务外，共享收藏协调锁；待确认开轮不进入时间线。先不增加 Emby 事件／映射表。

### H04 基线导入持久化

`history_import_previews` 保存 15 分钟有效的账户身份、完整收藏／历史指纹、冻结候选与汇总，不含凭据。过期后释放候选正文并保留过期身份；不进入 JSON，SQLite 恢复清除。`history_imports` 保存整体结果，`history_import_identities` 以 Bangumi 账户／work 形成长期唯一抑制，`history_import_requests` 保存原请求回执。四者没有远端工作队列语义。

preview／apply 都在本地事务中核对；apply 用 BEGIN IMMEDIATE 串行核验、整体写基线／身份／回执。指纹覆盖所有收藏 revision／身份及历史对象 revision，失败整笔回滚；网络请求数为零。已有整部完成（含撤销依据）不生成推断基线；重复导入不覆盖人工日期，基线不计入 viewings。已应用导入及请求／抑制关系随 v2 可迁移。
