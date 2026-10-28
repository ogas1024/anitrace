# H06 核心验收与交接

日期：2026-10-28。结论：**核心本地验收 passed；H05 可选辅助合成回归 passed。** 真实 Bangumi 章节读写、真实 Webhook、W16 使用观察及本轮 Docker 重建均为 not_run；旧 P5 不整体标完成。

起点是 `16d6d1b` 加上前轮因额度中断而未提交的 H05 工作区。重新检查后端、前端、Schema 与 H04/H05 浏览器行为后，将 H05 签名保存为 `9fc1068`；本轮分支 `codex/h06-core-acceptance`。顺序工作，同一 Agent 自审，无独立审查。未读取真实配置、凭据或现用数据库；所有写入仅发生在新临时合成库。未改变用户已决定暂缓调整的快捷入口和观看交互。

## 核心 W 矩阵

以下 passed 均指正式认证应用＋fake 外部 HTTP＋实际临时 SQLite；不等同真实服务验收。[机器证据](h06-core-evidence-2026-10-28.json)记录本轮浏览器返回值、检查结果与验收源码摘要。

| ID | 结果 | 本轮证据与实际范围 |
|---|---|---|
| W01 | passed | [history](../../backend/tests/test_history.py)：精确／日／月／年／范围／未知、时区跨午夜、日历与查询；核心浏览器未知补录→2018 年修正，两层同 ID，录入时间独立 |
| W02 | passed | [watching_actions](../../backend/tests/test_watching_actions.py)、[history](../../backend/tests/test_history.py)：累计保留旧日期、补齐未知、SP／8.5、锚点；experience＋local-viewings 浏览器验证一次平铺、独立补录、撤销后折叠及同轮完成不多计 |
| W03 | passed | [state_watching](../../backend/tests/test_state_watching.py)与 state 浏览器：五态、取消确认、暂停／继续同轮、完成后再次在看新轮；旧集状态和其他轮次保留 |
| W04 | passed | state_watching／watching_actions：明确拒绝、已写丢响应、确认后本地中断、同键、重启、JSON／WAL 恢复与旧动作回执；未决只读确认。浏览器分别验证本地原键恢复与远端只读恢复 |
| W05 | passed | history／watching_actions／[collections](../../backend/tests/test_collections.py)：官网五态观察、暂停轮、远端预检、两轮缺失及未决处理；不从观察时间制造观看日期，取消收藏保留本地资料 |
| W06 | passed | watching_actions＋[bangumi_provider](../../backend/tests/test_bangumi_provider.py)：章节身份／分页异常、逐目标结果、204／401／429、未收藏、no-op、最小 payload；五态副作用触发保护，不自动回写对抗。真实章节副作用仍未实测 |
| W07 | passed | 请求合并、后台预算、限流／总 HTTP 尝试预算、no-op；核心与 edges 浏览器时间线／日历／分页／修正上游增量为 0；不遍历旧看过章节 |
| W08 BGM | passed | [history_imports](../../backend/tests/test_history_imports.py)＋baseline 浏览器：30 候选、24+6 分页、29 新增、重复零新增、过期拒绝、丢响应原键恢复、基线不计观看次数、补年保留来源；预览／应用零上游请求 |
| W11 手动 | passed | history／watching_actions／state_watching：同键并发、不同输入冲突、同日独立完成不吞并；重放不新增轮次或复活已撤销记录 |
| W12 人工 | passed | state 浏览器与后端：冻结 revision 的集撤销、其他轮保留、完成锚点归零、本地与远端分项结果；core 补录修正及 edges 并发修正 409 后草稿／重新打开保留 |
| W13 业务 | passed | [auth](../../backend/tests/test_auth.py)与上述新增路由测试：session／CSRF／Origin／Bearer、混用、旧 revision、跨作品引用、存储失败回滚；核心浏览器退出后 timeline 为 401 |
| W14 | passed | 9 份当前浏览器脚本：1440／390／320px、深浅、长标题／缺图、菜单与对话框键盘／焦点、失败草稿、两层记录；edges 实际 24→27 行跨页归为同一事件，冲突草稿保留。实际 Motion 中间态与 reduced-motion 均检查 |
| W15 | passed | [history_portability](../../backend/tests/test_history_portability.py)、[固定旧样本](../../backend/tests/test_history_refactor_contract.py)、[portability](../../backend/tests/test_portability.py)：v1→v2、0004／0005／0006→0008、JSON／WAL、撤销／回执／未决保护；另将本轮页面下载的 JSON 实际导入、WAL 备份与隔离恢复，3 次观看与活跃轮保真，上游零请求 |
| W17 | passed | core 浏览器：**Emby 完全未配置且零绑定**，页面开始→记集／累计→暂停继续→完成→再次观看→未知补录／修正→两层历史→下载→退出；[新增完整故障隔离](../../backend/tests/test_h06_core.py)分别在已绑定但 Emby 503、关闭采集环境完成同一路径及 JSON 恢复，核心对 Emby 请求增量为 0 |

## H05 辅助回归

| 范围 | 结果 | 证据与限制 |
|---|---|---|
| W08 Emby、W09/W10、W11/W12 自动、W13 来源安全、W15/W17 辅助 | passed（合成） | [38 项 H05 测试](../../backend/tests/test_emby_watching.py)本轮随全套重跑；明确映射、可靠覆盖／弱摘要、迟到归轮／去重、人工保护、来源认证与体积限制、JSON／SQLite 恢复、拒绝／丢响应／五态副作用均保留。auxiliary 浏览器重新验证旧摘要→疑难确认→来源关联、关闭采集仍读历史、多章映射及保存失败保留 |
| W16、实际 Webhook／播放器 | not_run | 没有真实发送端／客户端样本，不声明 SenPlayer、Hills lite、VidHub 兼容；沿 [H05 接入边界](../reference/emby-watching.md)继续按实际问题核对，不要求用户组织设备矩阵 |

## 受影响 A 与旧 P5 回归

全套后端本轮重跑 **471 passed**（新增 2 项）；前端 **53 passed**，strict／Vite 构建通过。下表记录本地回归范围；不沿用旧日期计数冒充当前执行。

| A 范围 | 本轮结果 | 当前证据／未执行部分 |
|---|---|---|
| A01 | passed（本地） | foundation 的新目录／幂等／身份隔离／迁移／重启，portability 的独立 CLI；新建临时正式身份浏览器库 |
| A02–A04 | passed（本地回归） | collections 的完整分页／五态／空在看随机与筛选；controls 的偏好键盘修改、刷新持久化、失败保留；无真实账户操作 |
| A05–A10 | passed（fake） | collections／state_watching／watching_actions 的最小写入、失败／未决／幂等／同步原子性／外部变化；核心浏览器正常五态，state 浏览器远端拒绝与只读恢复 |
| A11 | passed（本地回归） | resource_authenticated／resource_tags 的正式保存／人工值／重启保真；controls 的编辑失败、禁用、关闭再开草稿 |
| A12–A16 | passed（fake 回归） | emby 的分季／范围／虚拟／STRM、失败／过期、重建／身份、筛选；本轮新增观看辅助不改变入库语义；真实浏览器对象路由未验 |
| A17/A18 | passed（本地／fake） | auth／foundation／collections 的认证、来源／代理、轮换、身份变化、缓存保留；core 退出后 401 |
| A19 | passed（本机 Chrome） | 当前浏览器实际布局与键盘；[桌面](../ui-h06-core-desktop.png)、[390px 深色](../ui-h06-core-mobile.png)、[320px 浅色](../ui-h06-core-light.png)已实际查看；真实 Safari／iOS 与屏幕阅读器未测 |
| A20–A22 | passed（实际 SQLite） | Schema／非法输入／拒绝覆盖、v1/v2、旧库升级、WAL 一致性与会话撤销、恢复不重放；额外本轮页面下载 JSON 的导入和 WAL 恢复 |
| A23 | **not_run（本轮容器）** | `docker info` 返回 OrbStack socket 不存在，未启动或配置全局虚拟化服务；旧 P4 arm64 证据保留为历史，不能代表 0008 当前镜像。当前源码通过本地正式入口验收，容器／TLS 反代重跑留 P5；无部署 |
| A24/A25 | passed（fake／本地） | bangumi_provider／watching_actions 的官方路径／UA／分页／204／限流／重试保护；auth 及历史新增路由的 Bearer／OpenAPI／混用拒绝。真实章节读写为 not_run |
| A26/A27 | passed（fake 回归） | emby 的完整 Agent 链路及部分失败、resource_authenticated／resource_tags 的允许站点单页与人工修正保真；真实媒体栈、可选蜜柑／Nyaa 自动读取未扩展 |

P5/T18 的受影响本地回归已记录；A23 当前镜像和更完整的发布验收仍缺，故不将旧 P5/T18/T19 整体标完成。H06 不以辅助客户端或部署为核心前置。

## 自审发现与处理

- 键盘控件脚本在登录后作品已出现、连接基线尚未启用状态控件时直接 `focus()`，后续 Enter 实际未送到控件。加入等待可操作状态与焦点断言后，原菜单／键盘／失败／草稿断言全部保留并通过；未改变产品行为。
- 旧 UI fixture 用相对海报路径，正式 v2 导出按契约拒绝。H06 runner 将合成海报设置成有效 HTTPS URL，浏览器只用本地素材响应这个固定 URL，其他非回环请求拒绝；导出与恢复使用同一真实页面资料。未放宽 Schema，也未把浏览器 mock 当真实 provider。
- 首批截图命中了页面退出／加载动画，未用于验收；最终按当前 history 页面、三条事件、无退出页、透明度 1 与 toast 消失重拍。动效证据另由 motion 脚本观察运行中动画，截图只证明稳定布局。
- 核对 H05 对 history／五态／恢复的差异：电影观察不隐式结束轮次，唯一同轮观察显式确认后复用；旧手动事实保持原义；导入请求键跨接口冲突保护与恢复关闭采集均经回归。未发现需要修改生产逻辑的核心缺陷。
- 修正文档中“ H03–H06 未实现”“H05 尚无配置”和 collection PUT 旧语义等陈旧状态，现行进度与已接受的五态行为一致。过去日期的审查记录保留原文。

## 复现与交接

项目根目录执行。Playwright 与 Chrome 使用机器上已安装的路径，不添加项目依赖或下载浏览器；`ANITRACE_PLAYWRIGHT_MODULE` 指向该机器实际安装的 Playwright 模块目录，`ANITRACE_CHROME_PATH` 可覆盖默认 Chrome 可执行文件。runner 遇端口占用会退出，不停止他人服务；为每个 fixture 新建数据库和浏览器 context，结束仅停止自己启动的服务。

```bash
(cd backend && UV_CACHE_DIR=/tmp/anitrace-h06-uv-cache uv run --offline --frozen pytest -q)
(cd frontend && pnpm test && pnpm build)
UV_CACHE_DIR=/tmp/anitrace-h06-uv-cache uv run --offline --project backend --frozen python scripts/check_docs.py
ANITRACE_PLAYWRIGHT_MODULE=/absolute/path/to/playwright node scripts/verify_h06_browser.mjs /tmp/anitrace-h06-new-evidence
UV_CACHE_DIR=/tmp/anitrace-h06-uv-cache uv run --offline --project backend --frozen python scripts/verify_h06_recovery.py /tmp/anitrace-h06-new-evidence/h06-browser-export.json
git diff --check
```

现用 production／demo／18003 体验库未读取或迁移，既有服务未替换。新程序用于旧库前仍须停止实例并显式运行带备份迁移；当前 head `0008_emby_watching`。Vite 大 chunk 提示与 Starlette/httpx 弃用警告保留，没有调阈值、删测试或关闭类型检查。CI、依赖扫描、真实服务只读／写入、Webhook 配置、NAS／Caddy／DNS、部署、push／远端 PR 均未执行。本地签名与整合结果见交付消息。
