# 开发指南

整个项目的执行与质量要求见 [开发规范](16-engineering-standard.md)；本文负责具体操作步骤，避免重复定义规则。

本文面向执行者，当前源码入口以 [范例说明](10-reference.md) 为准；业务规则以专题文档为准。目标是让每次修改可理解、可验证、可移交，不新增通用平台。

## 1. 工作区与工具

仓库根目录为本文件上一级。Python/Node 版本在 mise.toml，依赖在 backend/uv.lock 与 frontend/pnpm-lock.yaml；使用 uv、pnpm。首次安装按 [README](../README.md)，以后优先锁定安装，不因库有新版本而整体升级。

2026-10-26 已建立签名 Git 基线；开始工作时重新检查。按 [Git 工作流](17-git-workflow.md) 完成本地分支/提交/整合，不等待用户逐次提出。避免扫描 `.recovery/`、数据库、备份、依赖目录或任何机密文件。不要读取 `.env` 或已有服务凭据，也不要将它们作为调试输出。

本地示范使用 `backend/data/demo.sqlite3`；正式入口默认 `ANITRACE_DATA_DIR=/data`，本地模板为相对 backend 的 `data/production`，库名 `anitrace.sqlite3`。配置经 app.config 统一读取校验，不自动加载 .env；使用 [README 正式启动步骤](../README.md#启动本地正式入口)。生产与 demo 有库身份标记，不得混用。

## 2. 每轮开发顺序

1. 读取 AGENTS、STATUS 和本任务的契约；从 [任务清单](14-development-tasks.md) 选一个依赖满足的任务。
2. 查看当前代码和相关测试，记录已有用户修改；没有 Git 时也不能假设目录可任意覆盖。
3. 写出本轮范围、输入/输出与验收编号；常规实现决策自行处理，需求歧义才提问。
4. 实现一个可运行的小闭环。外部请求用 fake provider，缺真实凭据不阻塞本地开发。
5. 运行对应检查；修改数据库结构则加迁移并在临时库/副本验证，不拿现用数据库 downgrade。
6. 更新目标契约、实测命令、STATUS 和任务状态；记录仍未验证的事项。本地提交/整合按日常 Git 委托执行；push 和部署另按明确授权执行。

常用检查（项目根目录）：

```bash
(cd backend && uv run --frozen pytest -q)
(cd frontend && pnpm test)
(cd frontend && pnpm build)
uv run scripts/check_docs.py
```

离线环境只有依赖已缓存时才能加 `--offline`。若沙箱禁止默认 uv 缓存，可临时使用 `UV_CACHE_DIR=/tmp/anitrace-doc-uv-cache`；这不是应用配置。Python 命令仍经 uv 运行。仅改文档通常只需文档校验和人工一致性审阅；不要把旧测试记录当本轮重新执行。

## 3. 模块改动入口

| 工作 | 入口 | 应留在边界之外的内容 |
|---|---|---|
| HTTP 参数/错误/返回类型 | backend/app/api | 不直接组织完整同步算法 |
| 收藏、同步、来源、绑定、导出 | backend/app/services | 不依赖 React；不散落外部字段名 |
| 外站 HTTP 与 DTO 转换 | backend/app/providers | 不决定用户是否收藏、不修改资源备注 |
| SQLAlchemy/Alembic | backend/app/db、backend/migrations | 不在 GET/health 中自动迁移或初始化 |
| 登录、CSRF、Bearer | backend/app/auth | 不与 Bangumi 身份认证混用 |
| 浏览器请求、DTO | frontend/src/api | 不持有外部 token、不直接访问有凭据的服务 |
| 页面路由/查询参数 | frontend/src/pages | 不复制 provider 协议 |
| 卡片、收藏控件、资源编辑 | frontend/src/components | 不各自实现一套状态写入规则 |
| 颜色、尺寸、响应式 | frontend/src/style.css | 不新增大型主题系统来修局部样式 |

新模块按实际职责增加普通文件和函数即可；不用 Repository 基类、事件总线、插件发现或多层抽象。外部 HTTP 不占着数据库事务等待。业务事务短提交，失败保留旧确认数据。

## 4. Demo 到正式版的明确替换表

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

## 5. 数据变更与重构步骤

1. 列明变更前后的数据含义：作品身份、来源与人工标签、媒体绑定、收藏快照、偏好。
2. 正常表变更新增 Alembic revision，禁止改写已经交付并承载数据的旧迁移。存在数据时先做 SQLite 一致性备份；不直接复制活跃 WAL 主文件。
3. 新库升级、旧库升级分别验证；检查用户字段保真、约束、重复身份与外键。删除字段/整体重写另做转换器和恢复验证。
4. 按需同步 API DTO、前端类型、export Schema/旧格式读取器。派生外链通常不需持久化。
5. 记录升级前版本、备份、检查结果及回退路径。生产回退优先用旧应用＋备份，不能将会丢字段的 downgrade 当恢复方案。

可完全重构的含义是允许替换实现，同时保留用户要保留的数据和关系；不是要求永久兼容旧类、旧表或旧 UUID 算法。详见 [架构](02-architecture-data.md#6-重构边界) 与 [恢复](07-operations.md)。

## 6. 新资源站点的最小改动

按 [11](11-resource-tags.md) 核实单个公开资源页 → 添加独立读取器及精确域名登记 → 复用纯文本解析器 → 补合法/异常 fixture → 记录是否真实只读验证。站点无适配器时仍允许保存 URL 和粘贴标题，不把支持范围藏在前端。

解析扩充要带真实遇到的标题与误识别反例。只增加已需要的字段，不为未来网站造任意元数据框架。升级规则不能重写用户已保存的修正。

## 7. 对外契约的修改

当前 REST v1 与 export v1 是未正式发布的开发契约，可按用户新需求同步修订；修改后必须让文档、实际生成 OpenAPI、前端和测试一致。已经有外部调用者后，破坏性变化升级版本或协调迁移，不能悄悄改返回语义。

字段或规则变更至少检查：01 产品、02 数据、04 API、06 验收、09 Agent 示例、导出 Schema、13 UI、14 任务是否受影响。相同信息尽量只定义一次，其余文档引用。

## 8. 一次交付的记录模板

```text
日期 / 任务 ID / 范围：
变更：解决什么问题，用户现在能做什么
数据影响：迁移/备份/旧数据处理，无则明确无
验证：命令、通过/失败、证据位置、fixture 或真实服务
未完成：具体缺口及其后续任务
下一步：第一个依赖满足的任务
操作状态：本地实现 / 真实只读 / 真实写入 / 部署 / Git 分别记录
```

不要仅写“测试通过”“已完成 P1”，也不要把缺真实凭据等同于无法继续做 fake provider、导出或认证测试。

## 观看记录阶段入口（分阶段实现）

先读 [19](19-watching-history.md) 和 [H00 准备记录](reviews/h00-history-preparation-2026-10-27.md)，按 [H01–H06](14-development-tasks.md) 与当前实现授权执行。2026-10-27 已完成 H00–H02 的后端／迁移／导出恢复与 H03 核心页面；H04 本地快照基线预览／应用、设置入口与可迁移导入去重也已完成，下一步 H06 核心验收；H02 的章节协议与组合恢复见[自审](reviews/h02-watching-actions-2026-10-27.md)。复用现有 works、provider、operations、认证和导出流程，新增历史不能绕过正式 API 或落在 demo 内。不要按旧“不做逐集”规则拒绝新范围，也不要把准备契约当作集 API／Webhook 已可调用。

H00 已固定核心 DTO／字段与 BGM 协议清单，Emby 相关调查留到可选 H05；H06 核心验收不依赖 H05，无 Emby 时页面必须完整可用。每次迁移先备份、副本验收，连同 export v2／v1 导入器完成交付。本地源码、fixture 和临时库可按授权开发；读取真实播放数据、改 Bangumi 集状态、配置 Emby 通知或部署分别需要具体授权。
