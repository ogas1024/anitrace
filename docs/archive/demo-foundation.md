> 历史文档：保留阶段编号、决策来源和当时的执行说明；不是现行任务队列或授权。现状见 [STATUS](../STATUS.md)，工作流见 [维护入口](../../CONTRIBUTING.md)。

# 范例与接手指南

## 先知道当前是什么

用户于 2026-10-24 要求移除已有应用代码，再由当前 Agent 建立一个可模仿的实现。现在的 backend/frontend 是新的开发起点；旧目录在 `.recovery/`，默认搜索、交付和后续实现均不使用它。

范例贯通“当前资源来源、原始标题、确认标签与备注”。选择它是因为它能同时展示表单、API 契约、验证、错误、持久化和测试，不需要访问真实账户。2026-10-25 增加用户明确要求的 dmhy 公开单帖读取；纯文本解析与测试仍可离线。先按 [README](../../README.md) 启动，再读代码；不要把示范扩充成通用框架。

## 一次保存经过哪里

1. [ResourceEditor](../../frontend/src/components/ResourceEditor.tsx) 默认展示摘要，按需打开原生 dialog；桌面为对话框、手机为底部面板。管理草稿、提交与错误提示；关闭保留本页草稿，请求期间禁用表单与关闭，失败保留输入，确认响应后更新缓存和摘要并关闭。
2. [works API 客户端](../../frontend/src/api/works.ts) 负责路径和 DTO；[公共客户端](../../frontend/src/api/client.ts) 处理 JSON 与统一错误，不自动重放写操作。
3. [请求模型](../../backend/app/api/schemas.py) 验证 URL/note 两个必传字段及新增 source_title/tags、长度、URL 协议及账号密码；保存不访问来源网址。新增项省略时按全量替换清空。
4. [路由](../../backend/app/api/routes.py) 接收 HTTP、依赖认证与数据库会话，再调用业务函数。OpenAPI 从实际路由/模型生成，不再手写另一份完整 schema。
5. [业务函数](../../backend/app/services/resources.py) 确认条目存在，覆盖当前来源，用一次本地事务提交，返回已确认值；不修改收藏、不创建版本历史、不调用 provider。
6. [数据模型](../../backend/app/db/models.py) 和独立迁移负责持久化。请求不执行建表；迁移与模型的一致性由测试检查。
7. [流程测试](../../backend/tests/test_resource_flow.py) 从 HTTP 验证保存、替换、清空、失败不覆盖和重启保留；[边界测试](../../backend/tests/test_boundaries.py) 检查正常入口拒绝访问、示范限制与迁移。测试使用临时数据库并阻止真实 httpx 网络请求。

没有 Repository 基类、事件总线或每个函数一层接口。小功能直接按以上边界扩展。将来整体重写可以换目录、类、框架和表，只需保留所需数据含义并验证迁移与关键行为。

## 当前已实现与尚未实现

2026-10-26：下表已更新 P0–P3 正式能力；媒体墙/搜索的人工演示与真实收藏仍严格区分。正常 factory 读取显式配置，使用独立生产库；通过临时库实测，不代表已部署。

| 范围 | 当前情况 |
|---|---|
| `GET /api/v1/health` | 检查数据库已迁移到当前 head；不创建数据库、不输出配置 |
| `GET /api/v1/works/{work_id}` | 优先读取 24 小时内完整缓存；已配置 Bangumi 时按需补齐动画详情，失败不删除旧缓存；不会自动收藏 |
| `PUT /api/v1/works/{work_id}/resource` | 完整的本地来源替换流程；正式入口使用 session/CSRF 或 Bearer，示范入口仍受独立本机限制 |
| `POST /api/v1/resources/inspect` | dmhy 标题读取或粘贴标题解析；仅返回建议、不写数据库；正式入口要求认证 |
| `GET /api/v1/openapi.json` | 实际生成的当前接口说明，正常入口仍要求认证；未实现的路由不假装存在 |
| 数据表 | 原三表保留；`0003_p0_foundation` 新增 instance、sessions、provider_state、operations、preferences；`0004_emby_media` 新增 media_bindings 与 media_observations |
| 收藏 | 正式 /collections、/search、/recommendations 与状态 PUT 已接通官方 provider；完整同步、预检/type-only/读回、幂等、uncertain 已用 fake 账户验收。独立 demo 仍只修改人工状态 |
| 媒体 | 正式入口已实现只读 Emby 适配器、人工多目标绑定、完整分页观察、范围/聚合、过期/身份保护和先筛选后分页；fake HTTP 验收及单条目真实只读链路通过，浏览器对象页未验。demo 仍为人工状态 |
| 前端 | 正式登录/设置/退出、收藏媒体墙/搜索/详情、五态修改、同步、服务端偏好及次级媒体关联弹窗已接通。dev:demo 保留媒体墙、资源编辑、深浅外观和顶栏设置齿轮；示范设置页只保存本地评分偏好，不提供同步、导出或退出。不在生产构建启用示范 |
| 认证 | Argon2id、7 天 session/撤销、Origin/CSRF、5 次/分钟限流、可选 Agent Bearer、混合凭据拒绝、认证 OpenAPI 已验；缺凭据生产配置拒绝启动 |
| 部署与恢复 | init/migrate/prepare、JSON 导出导入及 backup/restore 已实现；Docker 正式镜像与隔离恢复经过本机验收，公网交付尚未执行 |

范例覆盖 A11 的资源编辑行为，以及 A01/A19 的部分持久化/布局场景。P0 正式入口的本地 A01/A17/A25 证据见 STATUS 与专项自审；P2 已补完正式资源与界面验收，见[自审](../reviews/p2-resources-ui-2026-10-26.md)。完整产品矩阵仍未完成。

## 演示入口不能当作生产认证

`app.main.create_app()` 读取正式配置，业务接口使用 cookie 或 Bearer，缺初始化凭据拒绝启动。显式注入数据库路径且未提供认证配置时仍拒绝业务访问，用于测试和本机示范装配。只有显式 `python -m app.demo` 才覆盖业务认证依赖，并要求本机客户端、127.0.0.1 Host、允许的 Origin（若请求包含 Origin）和演示 header。启动命令禁用代理头信任并固定监听回环地址。

`X-AniTrace-Demo: 1` 是演示标记，不是秘密或权限凭据。不得把这个入口反代到公网、开放 LAN，或把此 header 拷到正式 Agent 接入方案。P0 完成时，正式前端使用 session/CSRF，Agent 使用 Bearer；OpenAPI 应准确声明对应安全机制。是否保留独立本机示范入口可由实现者决定，但不能成为真实数据认证的后门。

示范只由 `init-demo` 显式初始化合成条目和公开条目缓存；GET/应用启动不会自动写入。人为收藏状态显式初始化到 demo 数据库的 collection_snapshots，可在本地修改；媒体状态仍只由 demo 入口组装。真实 provider 故障不能回退到假数据；正式初始化不能自动导入本地示范。

## 不开浏览器也能验证

先启动 README 中的本地示范后端。以下请求只访问本机合成数据，来源网址只是保存的文本：

```bash
curl --fail-with-body --silent --show-error \
  -H 'X-AniTrace-Demo: 1' \
  http://127.0.0.1:8000/api/v1/works/11111111-1111-4111-8111-111111111111

curl --fail-with-body --silent --show-error \
  -X PUT -H 'X-AniTrace-Demo: 1' -H 'Content-Type: application/json' \
  --data '{"source_url":"https://example.com/releases/demo","note":"合成示例版本"}' \
  http://127.0.0.1:8000/api/v1/works/11111111-1111-4111-8111-111111111111/resource

curl --fail-with-body --silent --show-error \
  -H 'X-AniTrace-Demo: 1' \
  http://127.0.0.1:8000/api/v1/openapi.json
```

只测试声明过的示范 ID；不要把虚构 Bangumi ID 发到真实 Bangumi。正式 Agent 的调用方式以 [Agent REST 文档](../guides/agent-api.md) 为准。

## 后续开发时沿用的检查方式

- 写入后读取并重建应用验证持久化，不能只断言服务函数返回值。
- 输入错误、未知 ID、网络/存储失败要验证旧值保留和页面不报假成功。
- URL、原始标题、备注和组名按文本处理；保存不爬取页面、不执行 HTML。独立 inspect 只能读已登记站点的合法资源页标题（当前为 dmhy），失败可纯文本解析；错误不回显可能带凭据的输入。
- 使用独立临时库测试迁移，不能拿用户现用库做 downgrade 或 destructive reset。
- 浏览器检查保存、刷新、覆盖、清空、422、网络断开、320/390px 布局；后续补登录与完整收藏流程。
- 同时检查弹窗 Escape/关闭保留草稿、Tab 焦点不逃出、保存成功关闭、后台刷新失败不卸载编辑器；深浅外观切换后的文字和错误提示均须可读。
- 当前锁文件和测试证明的是当前组合可运行，不证明它永远最佳。先补功能与验收，不因“可重构”而反复重写示范。

最先接手的工作见 [STATUS](../STATUS.md)；完整阶段顺序和可复制提示词见 [实施与交接](mvp-plan.md)。

界面观感以 [产品文档的视觉基线](../product/overview.md#6-视觉与交互基线) 为准，源码中的 CSS 变量是当前颜色与层次的集中入口。桌面和手机截图用于对齐方向；后续无需为了复刻合成横幅而加入另一套图片服务。

## 标签解析的新增范例

先读 [站点分发入口](../../backend/app/providers/resource_pages.py)，再阅读 [dmhy 读取器](../../backend/app/providers/dmhy.py) → [纯文本解析器](../../backend/app/resources/parser.py) → [标签模型](../../backend/app/resources/tags.py) → [标签检查](../../backend/tests/test_resource_tags.py)。前端 [ResourceTagsEditor](../../frontend/src/components/ResourceTagsEditor.tsx) 将调整字段默认折叠；ResourceEditor 负责取消旧请求、丢弃迟到响应及保留草稿。规则集中在 [资源标签文档](../reference/resource-tags.md)。

这是用户追加授权的示范扩展，不代表跳过 P0 认证；正式 Agent Bearer、收藏和 P4 导出恢复现已实现；证据见 STATUS。导出支持旧草案缺省字段，不重新解析人工标签。

## 媒体墙与搜索范例

2026-10-25 用户明确媒体墙应是类似 Flux 的优雅 Bangumi 前端，详情再承担媒体维护。默认首页现为 `/library/watching`，还有 wish/completed/on_hold/dropped 与 `/search?q=...`。主导航为在看/想看/看过与预留的观看记录；搜索收在桌面顶栏，手机为底栏上方悬浮球。其他分类从分类选择框进入。`/history` 目前仅为占位，不是观看记录功能。评分/排名默认关闭；正式入口使用服务端偏好，独立 demo 仍只保存在本浏览器。

阅读顺序：[LibraryPage](../../frontend/src/pages/LibraryPage.tsx) → [PosterCard](../../frontend/src/components/PosterCard.tsx) → [demoLibrary 客户端](../../frontend/src/api/demoLibrary.ts) → [demo 路由/读取器](../../backend/app/providers/demo_library.py)。收藏筛选在有限示范集合上先执行后分页；原始分类、筛选、搜索词、分页存 URL，详情返回保留这些条件。正式搜索接上游分页后不要沿用全量示范过滤的假设，见产品文档。

公开素材来自 Bangumi `GET /v0/subjects/{id}`，只取动画且排除被标为 NSFW 的条目；[清单](../../backend/app/providers/demo_catalog.json) 记录真实 ID、名称、日期、分数、排名、原海报地址和原始条目页。海报是本地开发用公开素材，来源说明在 [artwork README](../../frontend/public/artwork/bangumi/README.md)。本轮未访问账户/收藏 API。21 个 work 使用 `uuid5(NAMESPACE_URL, "anitrace:demo:bangumi:<id>")`，重复初始化只补不存在的 work，不覆盖资源。只有原 `11111111-1111-4111-8111-111111111111` 是虚构作品。

首次初始化人为分成 12 在看、5 想看、2 看过、2 未收藏（攻壳机动队 STAND ALONE COMPLEX、NEW GAME!!）。收藏状态保存在 demo 数据库，重复初始化不覆盖修改；媒体标记仍人为生成，不写入绑定。少量元数据和简介不等于完整 Bangumi 缓存实现。默认列表包含未关联、未知等状态，不能将其混进未入库；假数据只存在显式 demo 入口，正式 app 不注册 `/demo/*`。正常条目服务通过一个读取函数依赖被 demo 覆盖，不引入多层框架。

详情的 `links` 是派生值，不新增表或导出字段；[外链函数](../../backend/app/services/work_links.py) 负责类型/季和可用状态。Bangumi 来自真实 ID，资源链接取当前已保存 URL。芙莉莲的 TMDB 公共作品身份已核对，因此 demo 显示剧集页；它不是用户确认过的 Emby 绑定。正式 P3 已持久化经 Emby 核实的 TMDB 类型/季绑定；对象跳转仅使用运维显式配置的已核对模板，不猜 API 地址。当前没有真实 Emby 浏览器跳转验收。

范例增加的 [后端测试](../../backend/tests/test_demo_library.py) 覆盖显式初始化、原资源保留、筛选/分页、两种标题搜索、状态一致、假 ID 不外链、过期不计入已/未入库、demo 隔离与外链脱敏。生产认证、完整收藏搜索、状态写入、真实匹配和跨设备偏好仍是后续任务。

状态操作见 [CollectionControl](../../frontend/src/components/CollectionControl.tsx)：卡片和详情共用，想看→在看、在看→看过、未收藏→想看有直接按钮，选择框覆盖五态。按钮与卡片导航分开，触控不依赖 hover。`PUT /api/v1/demo/works/{id}/collection` 只在 demo app 注册，输入 status/expected_revision；SQLite 条件更新阻止旧 revision 覆盖，确认响应后更新详情并失效列表/推荐缓存。失败保留原状态、不自动重发，可刷新后重试。它不是正式收藏接口的幂等/远端确认实现；P1 已使用独立正式 API 适配，并补充 uncertain/409 和请求键恢复；正式流程的证据见 STATUS。

标题使用 Bangumi 的 name_cn（无中文则 name），保留完整名称，不自行起别称；搜索示例同样使用完整条目名。海报卡片为标题预留两行，年份和操作区域对齐；长名称卡片可截断显示，但详情、title 与无障碍名称保留原文。

## 正式开发入口

示范到正式认证/数据流的逐项替换见 [开发指南](#demo-到正式版的明确替换表)，按 [任务清单](mvp-tasks.md) 从 T18/P5 继续；不能直接更名 demo 数据库或复用演示状态 PUT 作为正式 Bangumi 写入。

## Demo 到正式版的明确替换表

P0/P1 已完成认证、收藏/搜索/详情、可靠状态写入和服务端偏好的替换；P2 已完成正式资源流程与桌面/手机界面验收。下表保留替换要求供核对。正式客户端不调用 demo 适配器；P3 已接通正式绑定/观察及媒体弹窗，真实 Emby 联调另记。

| 现有示范 | 正式实现必须做什么 | 通过条件 |
|---|---|---|
| app.demo / X-AniTrace-Demo | 独立保留本机范例；正式 app 使用 session/CSRF 或 Agent Bearer | 正式实例不存在 `/demo/*`，携带 demo header 不能越权 |
| 示范 credentials=omit | P0 已改为正式同源 cookie；写请求内存 CSRF；401 进入登录；不携带 Agent token | A17/A25；正式浏览器请求没有 demo header；dev:demo 才启用示范 |
| 原 client.ts 必须解析 JSON | P0 已处理 204；组合页面取消信号与请求截止时间 | logout 204 不报错；传 signal 不使超时失效 |
| demoLibrary.ts 的 catalog | 正式 `/collections` 与 `/search`，保留不同分页/筛选语义 | 收藏计数/搜索总数正确；无静默 demo 回退 |
| demo PUT 返回 WorkDetail | 正式 PUT 返回 200 `{work,operation_id}` 或 202 Operation | 前端显式分支处理，不把 202 当已保存 |
| 人工收藏/入库、固定清单 | 身份绑定、真实已确认快照、持久绑定/观察 | 演示记录不自动搬进正式账户 |
| UUID5 示例身份 | 正式新 work 生成 UUID（当前选 UUID4），以 subject ID 唯一关联 | 重复读取/搜索同一条目复用同一 work |
| 本地评分开关 | 服务端 preferences；不自动拿浏览器值覆盖服务端 | A04 跨设备可复现；主题外观仍可仅本地保存 |
| 公共示范海报路径 | Bangumi 缓存返回的已验证 HTTPS 图片与缺图态 | 不依赖示范 jpg；外部图片用 no-referrer |
| demo 文案和全局反馈 | 正式连接/更新时间与确认结果；保留清晰错误 | 不再出现“已入库”人工数据或错误成功提示 |

当前资源 PUT/inspect 的语义可复用，不因替换认证而重写解析器。CollectionControl、PosterCard、ResourceEditor 和界面布局可复用；对真实服务增加状态和错误分支，而非继续堆假按钮。

生产初始化必须创建/迁移独立新库，不能将 demo.sqlite3 直接更名投入使用。若用户有需要保留的 demo 资源备注，先在副本中列出明确选择的 work/来源并征求迁移范围；不得把人为观看状态、虚构 ID 或演示入库信息当真实数据迁移。
