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
    Browser[浏览器] --> Caddy[Ali-0 Caddy HTTPS]
    Caddy --> App[NAS AniTrace 静态前端与 API]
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

字段名是逻辑契约，允许有实现辅助字段。所有时间存 UTC RFC3339，UI 按浏览器时区显示。不要把远端收藏更新时间当“看完日期”。

| 实体 | 关键字段与约束 |
|---|---|
| `works` | `id` UUID 主键；`bangumi_subject_id` 正整数唯一；缓存 `name/name_cn/image_url/summary/air_date/score/rank`；`metadata_checked_at`；`created_at` |
| `collection_snapshots` | `work_id` 唯一外键；`status` 五枚举或 null；`present`；`confirmed_at`；`revision` 递增；`missing_runs`；`first_collected_locally_at` |
| `resource_notes` | `work_id` 唯一外键；`source_url` 可空 http/https URL；`note` 最长 2000；`source_title` 可空、最长 1000；`tags` 为有限结构的 JSON；`updated_at`。更新覆盖当前值，不建版本表；[标签规则](11-resource-tags.md) |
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

- 后端第一版只运行一个 worker。一个 Bangumi 服务锁串行化全量同步和状态写入；锁占用时写请求快速返回 `BUSY`，不无限等待。Emby 使用独立锁。
- 同步先完整拉取到暂存集合，通过校验后原子更新；不能边翻页边把旧数据标记删除。
- UI 提交 `expected_revision`。过期本地版本返回 409，让页面刷新；这只防本地旧页面，不能声称阻止 Bangumi 其他客户端的并发改动。
- SQLite 开启外键、WAL 和合理 busy timeout；迁移独立执行后才启动服务。写锁短持有。
- 状态写入与定时同步不互相用旧缓存覆盖。重复浏览器提交使用幂等键；规则见 API 文档。
- 恢复后未结束的写操作标记 `uncertain`，只读确认，不自动再次发送。

## 6. 重构边界

**随时可能完全重构是开发前提，不只是以后允许优化代码。** 前端界面、后端语言与框架、认证方式、外部平台、API、数据库引擎与表结构、内部身份模型和导出格式都可以替换。现有实现没有必须保留的地位；不要求未来改造始终围绕第一版架构进行。

需要延续的是用户希望保留的数据含义和关系，以及可验证的迁移/恢复能力，不是旧表名、字段名、UUID 方案或 JSON 形状。若新模型改变身份或拆分作品，应明确旧记录到新记录的映射；无法无损转换的信息须保留在旧备份或兼容字段中并说明，不能静默丢弃。是否主动舍弃旧信息由用户决定。

当前 API v1 和 export v1 仍须按契约实现，保证这一版前后端和导出工具能够协作；将来可以发布 v2 并配套转换器。无需永久运行旧 API，或让新数据库模拟旧表；必须能验证旧数据迁移到新实现后的结果。备份可以恢复旧版本，语义导出与转换器才负责跨实现迁移。

外部 Agent 使用 API 后也遵守这一边界：同一版本不悄悄改变语义，破坏性变更换版本或同时迁移调用者；这不限制内部整体重写。第一版无需实现版本协商或能力发现服务。

开发时采取以下具体约束：

- 页面通过应用 API 访问数据，不依赖数据库或外部平台的原始响应。
- 平台访问、业务规则、持久化和认证分开组织，但不为每个函数建立通用接口。
- 关键验收围绕用户行为和数据语义，不锁死组件树、内部函数或 SQL 形状；实现替换后可以复用验收场景。
- 每轮迁移都在副本上验证，并保留可回退的旧数据与对应应用版本；不能用“将来都能重写”为理由省略数据保护。
- 不预先开发插件平台、通用同步引擎或跨所有数据库的抽象层。保持第一版小而清楚，降低整体替换成本。

work UUID 不等于 Bangumi ID；当前外部身份单独保存，未来增加其他平台关联时迁移即可。无需现在支持“没有任何 Bangumi 条目的新作品”。

SQLite 备份负责原样恢复；版本化 JSON 负责跨实现迁移，两者不同。导出包含已取消收藏但仍有本地数据的 work，禁止导出 session、密码哈希、API 凭据、原始响应或日志。导入默认写新数据库，不调用任何外部写 API。契约见 [运维文档](07-operations.md)。
