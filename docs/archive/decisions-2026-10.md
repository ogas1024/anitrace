> 历史文档：保留阶段编号、决策来源和当时的执行说明；不是现行任务队列或授权。现状见 [STATUS](../STATUS.md)，工作流见 [维护入口](../../CONTRIBUTING.md)。

# 决策与事实来源

核对日期：2026-10-25。文档表示设计输入，不表示线上部署状态已验证。

## 1. 决策来源

| 事项 | 来源与结论 |
|---|---|
| 首要目标 | 用户：自己的 Bangumi 前端，厌烦社交 UI；媒体联动只是辅助 |
| 状态 | 用户：与 Bangumi 对齐，以 Bangumi 为准；主用想看/在看/看过 |
| 逐集记录 | 旧范围不需要；用户于 2026-10-26 修订为可选的观看历史／续看线索，并接入 Bangumi 集状态读写；仍以条目为中心，见第 8 节 |
| 资源版本 | 用户：只保存当前来源，替换后不保留旧版本历史 |
| 资源填写 | 用户：手工填写来源；2026-10-25 增加自动读取 dmhy 标题和常用标签，失败可粘贴标题，保留原文、允许人工修正；见 [资源标签](../reference/resource-tags.md) |
| 多来源资源 | 用户于 2026-10-25 补充蜜柑、Nyaa 及未来站点；采用站点读取器 + 共用标题解析/数据，当前只有 dmhy 自动读取已实现 |
| 媒体身份 | 用户：115 整理尽量按 TMDB；接受候选＋人工确认 |
| 首页 | 用户：在看为空时随机展示一批想看 |
| 展示 | 用户：简洁海报卡片，信息不要太详细；评分排名可选，社交内容不要 |
| 媒体墙与快捷动作 | 用户于 2026-10-25 指定 Flux 方向，完整条目名称、卡片对齐；想看→在看、在看→看过、未收藏添加均需直接操作；详情提供可靠外链 |
| 视觉方向修订 | 用户于 2026-10-25 指定 SenPlayer / VidHub 式精致优雅的媒体库体验；作品优先，编辑收起，不扩展播放；逐集排除项已由 2026-10-26 新需求替代。深色默认、浅色切换和手机底部编辑面板为当前实现选择 |
| 搜索与主导航 | 用户于 2026-10-26 要求搜索不再独立占栏：桌面与顶栏一体，手机为底栏上方悬浮球；为观看记录／足迹／时间线预留主导航栏位。同日要求设置回到顶栏齿轮，不把设置做成第五个主导航栏；示范与正式入口都保留该齿轮 |
| 部署 | 用户：Web、NAS Docker、Ali-0 Caddy 公网反代 |
| 可重构 | 用户再次明确：从开发开始就以前端、后端、数据随时可能完全重构为前提；未来可能换平台，近期专注 Bangumi。当前技术基线与契约不永久冻结 |
| 初始交付方式 | 用户：先把文档落实，之后由成本更低的模型执行 |
| 最新重置与示范授权 | 用户于 2026-10-24 要求清除旧代码、由当前 Agent 建立示范再交接；旧目录移入可恢复备份，新示范不等于完整 P0，未授权真实服务写入或部署 |
| Agent 接入 | 用户：未来可能自动化整个媒体栈；本轮继续写文档，暂不管其他模型的代码。明确要求普通 REST API 足够，不做过度复杂的 Agent 平台 |

## 2. 工程默认与原因

- **React/Vite + FastAPI + SQLite**：简单 SPA、明确 API、单用户持久化；不是用户指定语言，不代表唯一可行选择。
- **一个容器、一个 worker**：降低运维和并发复杂度；未来扩展再改变部署模型。
- **独立本地登录＋服务端个人 token**：避免把浏览器登录绑死在 Bangumi OAuth；不提前建设多用户授权体系。
- **读缓存＋在线写穿＋读回确认**：尊重 Bangumi 权威；不为偶发断网建立离线同步产品。
- **15 分钟同步、30 分钟媒体过期、随机 3 部、默认隐藏评分**：可调整的初始值，不是不可变需求；随机数量以当前产品文档为准。
- **Agent 共用 REST API＋一个 Bearer token**：满足个人自动化入口；细分权限、能力发现、MCP、通用 Webhook 平台、专用编排系统均不做；新观看阶段允许专用 Emby 入站通知。OpenAPI 由后端自动生成，不手写另一套完整接口模型。
- **当前资源一条 URL＋原始标题＋常用确认标签＋备注**：满足已确认需求；多绑定只表示覆盖关系，不引入多版本历史。
- **本地 UUID＋单独外部 ID＋版本化导出**：用小成本保留迁移空间；不预先实现所有平台。
- **社区映射非必需**：第一版人工候选确认足够，避免被非权威覆盖率牵制。

执行者可以在出现具体证据时改工程默认，但须记录理由、影响和验证；不能借此重开已确认的产品范围。

### 技术选型复核

当前组合是合理默认，不是经过性能或模型能力测试得出的“最优方案”。选择标准是单用户部署省事、业务行为容易验证、HTTP API 清楚、已有数据能够迁移；不追求最大并发或最多扩展点。

| 可行方案 | 对本项目的收益 | 代价与当前判断 |
|---|---|---|
| React/Vite + FastAPI + SQLite（当前） | FastAPI 原生提供请求模型校验和 OpenAPI；生产只运行一个后端服务 | 开发维护 TypeScript/Python 两套依赖，接口类型需要保持一致。当前继续采用，尚无具体需求证明换栈收益更大 |
| React/Vite + TypeScript 后端（如 Hono）+ SQLite | 前后端统一语言和包管理，仍可提供独立 REST API | 仍需选择和接好校验、OpenAPI、持久化和迁移方案；统一语言不等于自动减少业务复杂度。如果用户明确优先单语言，可重新选择 |
| Next.js + SQLite | 同一框架提供页面与 HTTP 路由，也能供移动端或 Agent 调用 | 当前没有 SEO/SSR 需求，其额外能力不是本项目的必要条件；当前不因“全栈框架更少”而切换 |

前后端分离不要求两种语言、两个容器或两个域名；移动端和 Agent 所需的是明确的 HTTP API。以后要让 Agent 调用，也不要求后端使用 Python。SQLite 适合当前单用户、单实例、数据库与应用同机的部署；这里的 NAS 持久化目录指 NAS 宿主机本地磁盘，不把活跃数据库放到远端网络共享挂载上。

“随时可以重构”依靠清楚的数据归属、可验证的导出/恢复、集中访问外部服务和明确 API 边界。不要为此引入通用仓储基类、插件系统或每个函数一层接口。数据模型中的逻辑职责允许在实现中合并组织；不得为了减少文件或表的数量而丢失来源、身份、同步结果等必要语义。

复核依据：[FastAPI 功能](https://fastapi.tiangolo.com/features/)、[Hono Node.js 支持](https://hono.dev/docs/getting-started/nodejs)、[Next.js HTTP 路由](https://nextjs.org/docs/app/api-reference/file-conventions/route)、[SQLite 适用场景及限制](https://www.sqlite.org/whentouse.html)。框架能力来自官方说明；适合本项目与否是以上需求下的工程判断，不代表官方推荐该组合。

## 3. 官方资料

| 来源 | 已核实用途/限制 |
|---|---|
| [Bangumi API 入口](https://bangumi.github.io/api/) / [官方 OpenAPI](https://github.com/bangumi/api/blob/master/open-api/v0.yaml) | 收藏五态、认证、分页、局部修改、用户身份、搜索；无固定 TMDB 字段；更新时间有已知限制 |
| [官方 UA 建议](https://github.com/bangumi/api/blob/master/docs-raw/user%20agent.md) | 非浏览器调用包含开发者个人标识和应用名；分发带版本，开源附主页；不使用库默认 UA |
| [官方授权说明](https://github.com/bangumi/api/blob/master/docs-raw/How-to-Auth.md) / [个人令牌入口出处](https://github.com/bangumi/api/blob/master/open-api/api.yml) | Bearer header；个人令牌入口与 OAuth 授权码/refresh 是不同接入选择，不能混用 |
| [官方 API 分层](https://github.com/bangumi/dev-docs/blob/master/README.md) / [服务端 OpenAPI](https://github.com/bangumi/server/blob/master/openapi/v0.yaml) | 公开 v0、旧接口、站内私有接口的区别；收藏分页上限 50；接口源定义用于交叉核对 |
| [Bangumi Archive](https://github.com/bangumi/Archive) | 公共 wiki 元数据快照，不是个人收藏数据库或同步接口；第一版不接入 |
| [Emby Item Information](https://dev.emby.media/doc/restapi/Item-Information.html) | ProviderIds、类型、编号/合并编号、虚拟与远程媒体的区分 |
| [Emby 季接口](https://dev.emby.media/reference/RestAPI/TvShowsService/getShowsByIdSeasons.html) | 可以读取系列下的季；部署版实际字段须只读联调验证 |
| [Emby API key](https://dev.emby.media/doc/restapi/API-Key-Authentication.html) | 服务集成认证；采用请求头，不用 URL 查询参数 |
| [React SPA 构建](https://react.dev/learn/build-a-react-app-from-scratch) | 本项目选择 Vite SPA 的工具依据，不声称它适用于所有产品 |
| [FastAPI 模块组织](https://fastapi.tiangolo.com/tutorial/bigger-applications/) | 路由模块化；API 与服务层分离是本项目设计 |
| [SQLAlchemy SQLite](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html) / [Alembic](https://alembic.sqlalchemy.org/en/latest/tutorial.html) | 数据持久化和显式迁移工具 |
| [sqlite3 backup](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup) | 一致性数据库备份能力 |

候选增强可参考 [open-ani/bangumi-tmdb](https://github.com/open-ani/bangumi-tmdb)，它是社区数据，不是官方完整映射；第一版不锁定其 API、覆盖率或可用性。115 飞书文档此前未能通过浏览工具读取，不能据此宣称 115lite 有稳定公共 API；本方案不依赖它。

## 4. 本地 Homelab 依据

以下文件在前期设计时只读核对，未连接 NAS/Ali0；部署前重新检查，不能把仓库记载当运行验证。

- Homelab 的 `AGENTS.md`：配置即文档、Compose、生命周期和秘密边界。
- `hosts/ali0/caddy/README.md`：HTTPS 公网入口，`import home <port>`，easytier 优先、tailscale 兜底。
- `hosts/home/emby/README.md`：内网 API、115lite 播放反代、媒体路径与 TMDB 网络依赖。
- `hosts/home/115lite/README.md`：整理、生成 STRM、302 播放；与 AniTrace 的职责分开。

这些路径相对于独立的 Homelab 仓库（本机 `/Users/ogas/Projects/Homelab`），不是 AniTrace 检出内容或 CI 依赖。部署时在具备访问权限的环境核对，不在项目文档中建立仅开发机可解析的文件链接。

当前配置调查没有发现可继承的统一认证层，因此不把 Caddy 反代等同于登录保护。实际媒体的 ProviderIds 覆盖率、TMDB 分季准确度、API 权限和资源替换后的刷新延迟仍需真实只读验证。

Bangumi 复核补充：原文 UA 描述未明确开发者标识，分页未明确上游 50 条上限，本轮已补齐并加入 A24。未发现可引用的官方固定速率额度或全量同步频率要求；15 分钟同步、缓存 TTL、写前后读取与幂等是项目策略。官方接口契约核对不等于实际账号联调，亦不代表官方对整个架构的背书。

## 5. 未决事项如何处理

产品范围和本地实现无需再等待访谈。部署地址/凭据、真实匹配样本、真实写入测试对象和生产备份目标属于部署/联调输入，见运维文档。实现遇到超出当前规则的特殊番剧，先保留手动关联和 unknown 状态，记录实例，不自行扩展为复杂媒体管理系统。

## 6. 本轮文档复核（2026-10-25）

新增总览、开发指南、UI 规范、可执行任务与验证门槛；这些是文档工作，不代表正式功能已经实现。补齐按 request key 查询未决操作的目标 REST 路径，避免丢响应后盲目重发；统一 revision、健康检查与 demo/正式边界。

本轮实际读取了 [官方 v0 原始定义](https://raw.githubusercontent.com/bangumi/api/master/open-api/v0.yaml)、[UA 建议](https://raw.githubusercontent.com/bangumi/api/master/docs-raw/user%20agent.md) 与 [Emby API key 认证](https://dev.emby.media/doc/restapi/API-Key-Authentication.html)。确认搜索仍标注实验性、UA 要包含开发者标识/应用名、Emby 支持请求头认证。未进行真实账户读写。官方搜索说明中的 nsfw 总述与字段描述存在不同表述，本项目不主动添加该筛选；实现时用授权上下文和实际响应验证，不能凭描述猜可见范围。

## 7. 主动 Git 工作流（2026-10-25）

用户希望无需亲自决定所有 Git 操作，让 Agent 主动选用合适做法。本项目将其落实为日常本地 Git 委托，取代逐次等待初始化/提交指令；流程见 [17](../maintainers/git.md)。短期任务分支、签名提交、按需 worktree、检查点、本地整合与保留历史的回退由 Agent 负责。推送、远端变更、丢弃已有工作、共享历史改写与部署仍保持明确确认边界。

采用仓库文档＋AGENTS 自动入口，不新增需手动调用的 Skill，也不修改全局 Dotfiles。具体分支/合并默认是本项目工程选择，不声称是唯一 Git 最佳实践。当前交付为流程文档；是否已建立实际基线以 STATUS 和 Git 现状为准。

## 8. 观看记录需求修订与公开核对（2026-10-26）

用户本轮明确：条目五态保持 Bangumi 一致；开启再次观看改回在看，手动完成本轮改看过，历史支持多次。集记录用于时间线和续看，可以写回 Bangumi；不要求逐集打卡，不以集完成度自动修改条目。总时间线与作品时间线是同一份历史的不同视图。用户偶尔仍在官网操作，官网状态需同步，但不能把补标时间当观看日期。

现有 Bangumi 看过主要是过去观看的补标；Emby 使用一两个月，完整播完记录可作为可信历史，但不凭摘要字段伪造多次日期。SenPlayer、Hills lite、VidHub 是目标客户端。用户报告 Emby 支持 Webhook，偏好可靠记录自动入账、疑难待确认；没有进行本轮真实事件或写入验收。前期提出的“重看时 BGM 仍保持看过”已被用户纠正并废弃，不得恢复为实现方案。

本轮只授权文档。工程默认包括本地轮次／记录、按需章节缓存、独立来源鉴权、粗时间模型、export v2 目标、H00–H06 任务；它们不是已实现能力。完整产品语义见 [19](../product/watching-history.md)。

| 本轮实际查阅的官方来源 | 能证明什么／不能证明什么 |
|---|---|
| [Bangumi 当前 v0 原始定义](https://raw.githubusercontent.com/bangumi/api/master/open-api/v0.yaml) | 章节列表／收藏读写、批量 episode_id+type、204、各自分页、updated_at 为 Unix 秒且 0 未知；批量写重算完成度。未证明真实账户副作用或部署版一致；H00 应记录采用的固定提交和 fixture |
| [时间线接口讨论 #210](https://github.com/bangumi/api/issues/210) 与 [API 分层](https://github.com/bangumi/dev-docs/blob/master/README.md) | p1 时间线存在但属于网站私有接口、无兼容保证；本轮公开 v0 定义无 timeline。无需据此声称 Bangumi 完全没有时间线 API |
| [Emby Playback Check-ins](https://dev.emby.media/doc/restapi/Playback-Check-ins.html) | 播放器向服务器上报开始／进度／停止，亦可手动标记看过；不证明 Webhook 送出相同字段 |
| [Emby Webhooks](https://emby.media/support/articles/Webhooks.html) | 官方有通知能力并注明 Premiere；实际版本的鉴权、事件与重试待验证 |
| [Emby 用户播放数据定义](https://dev.emby.media/reference/RestAPI/PlaystateService/postUsersByUseridPlayeditemsById.html) | Played／PlayCount／LastPlayedDate／位置等摘要字段存在；不是每次完整观看的账本，本轮未调用该写接口 |

用户提供的官网截图用于理解逐集交互（含 SP／小数编号），不替代公开 API 契约，也不复制其 UI。用户时间线网页本轮浏览工具无法读取，未声称审阅其个人历史。公开资料核对不使用私人凭据，不修改外部服务。

### 同日补充：页面优先、Emby 可选

用户纠正上一版交付门槛：SenPlayer、Hills lite、VidHub 分散在不同设备，Agent 无法直接测试；用户也不总通过自己的 Emby 观看。进度主要依靠页面，设计核心功能时可以先当 Emby 不存在。状态与 Bangumi 同步，历史／时间线由本服务维护，Emby 仅是减少手工记录的自动辅助。

据此修订 H00–H04/H06 为可独立交付的核心，H05 改为可选导入／映射／自动记录，W16 改为可选实际使用观察，新增 W17 无 Emby 核心闭环。原“三客户端实测作为交付门槛”的安排不再适用，不要求用户组织设备或承担文档／代码审查。实现者仍负责应做的验证与自审；通过日常使用反馈打磨，允许前后端／API／数据彻底重构，迁移保留用户需要的历史。这不是降低数据正确性要求或授权丢数据。
