# P5 发布与整体验收

日期：2026-10-28。起点 `c17bba4`，分支 `codex/p5-release-acceptance`。本轮授权开始 P5；顺序执行，同一 Agent 自审，无独立审查。**T18 本地正式功能矩阵通过；T19 首次公网发布、真实只读与 NAS 原机验收通过。** 真实 BGM 收藏／章节写入仍为 not_run。后文保留本地阶段与发布阶段的不同证据。

生产应用、API、依赖和迁移未改；新增验收 fixture／浏览器场景，扩展容器验收，整理可审阅的[部署候选](../../deploy/p5/README.md)。本地阶段没有读取真实配置、凭据、现用正式／demo 数据库。随后用户确定正式域名、指定 token 文件、授权生成初始密码并部署，以及单独授权 Bangumi 经现有 LAN 代理；程序受控使用秘密，内容未显示或入仓库。NAS 使用新正式库，旧本机 production／demo 未读取或升级。真实只读与发布证据见末节。

## A01–A27 当前本地矩阵

下表每项 `passed` 都限定本地合成环境。完整后端重跑 471 项，前端 53 项；测试阻止真实 httpx 外网。浏览器走正式认证、真实业务 API 与新临时 SQLite，外部服务使用 fake，不能称真实写入验收。

| ID | 本地结果 | 本轮证据／实际范围 |
|---|---|---|
| A01 | passed | `test_foundation.py` 的新目录、身份隔离、幂等、重启；两架构镜像全新目录自动初始化 `0008`；旧 P4 临时库由入口备份升级 |
| A02 | passed | `test_collections.py` 完整 51+ 分页、五态、私有可读收藏、过滤与原子提交；`test_bangumi_provider.py` 官方形状 fixture |
| A03 | passed | collections 的 0／3／40 想看、空在看、全量抽样、入库筛选与分页；不是只抽当前页 |
| A04 | passed | collections／auth 的服务端偏好；controls 浏览器键盘开关、刷新保真、失败保留；容器重启和恢复仍保留评分开关 |
| A05 | passed（fake） | [P5 搜索浏览器](../../scripts/verify_p5_browser.js)登录→搜索新条目→加入想看→改搁置；core／state 场景在看／看过／再次观看；收藏 provider 最小 type-only 请求由后端协议测试验证 |
| A06 | passed（fake） | collections／bangumi_provider 的 401／429／4xx；P5 页面故障由 fake 拒绝，旧状态仍为搁置，3 次明确操作只发 3 次尝试，无自动重试 |
| A07 | passed（fake） | collections／watching_actions／state_watching 的已写丢响应、原键查回、重启未决只读确认；state 浏览器远端拒绝和丢响应恢复 |
| A08 | passed | 同键同输入命中、不同输入和旧 revision 409、并发与历史意图互斥；edges 浏览器并发修正失败保留草稿 |
| A09 | passed（fake） | 中间页失败、重复页、total 改变保留完整快照、成功时间及缺失计数 |
| A10 | passed（fake） | 官网状态变化、两轮缺失退出列表；保留 work／来源／绑定及本地历史，不造实际观看日期 |
| A11 | passed | resource_authenticated／resource_flow／resource_tags 的 URL／文本安全、保存与重启保真；controls 的失败草稿；P5 页面真实保存来源／备注、刷新及下载导出保留 |
| A12 | passed（fake） | emby／emby_real_shapes 的候选确认、同名不同季；未确认不判 present |
| A13 | passed（fake） | 电影／季／空壳／虚拟集／STRM 与无播放请求；观察不写进观看历史 |
| A14 | passed（fake） | 分部区间、合并集相交与未知编号；不借入库结果改 BGM 集状态 |
| A15 | passed（fake） | Emby 断网／401／中间页／过期保留旧观察并呈 unknown；无 Emby／已绑定但 503／辅助关闭均不阻塞核心页面 |
| A16 | passed（fake） | 精确唯一 ID 修复、歧义重确认、服务器身份变化与来源保留 |
| A17 | passed | auth／foundation 的未登录业务／导出／文档、CSRF、Origin、限流、代理来源、撤销；容器实际 TLS 的 Cookie／跨站拒绝与恢复后旧会话 401 |
| A18 | passed（fake） | token 拒绝／身份变化停止写入和同步，不混合收藏，保留本地登录与缓存 |
| A19 | passed（本机 Chrome） | 11 份浏览器脚本；1440／390／320px、深浅、长标题／缺海报、对话框键盘与焦点、Motion 中间态及 reduced-motion；本轮截图实际查看，见[新增缺图详情](../ui-p5-search-resource-mobile.png) |
| A20 | passed | portability／history_portability 的 v1／v2、字段保真与 Schema；页面 JSON 实际导入；容器内同一页面资料的历史／作品／偏好往返比较 |
| A21 | passed | 无效版本、重复 ID、错误范围／状态、旧目标拒绝、dry-run 零写入、失败无半库；文档 Schema 合法／非法样本 |
| A22 | passed | 活跃 WAL 一致性备份／隔离恢复、session 撤销、未决不重放；页面下载恢复 3 次观看与活跃轮，恢复上游请求 0；容器恢复保留 10 条历史记录 |
| A23 | passed（本机） | 当前固定摘要镜像 arm64 原生／amd64 仿真；非 root、只读根、单 worker、无 demo、health、SPA／API 404、实际回环 TLS、SIGTERM、重启、备份恢复和迁移失败停止。NAS／Caddy／公网另列未执行 |
| A24 | passed（fake HTTP） | UA／header Bearer、每页≤50、204、401／429、跨域／体积防护与只读重试；章节路径／预算及写入不重放 |
| A25 | passed | auth／history 等新增路由的有效／无效／未配置／轮换 Bearer、混合 cookie 拒绝、CSRF 区分及自动 OpenAPI security；容器基础配置未启用真实 Agent |
| A26 | passed（fake） | emby 中正式 Bearer 按 BGM 定位→来源→绑定→202 刷新→操作查询→重读观察；部分失败保留已成功来源，不假装跨接口原子 |
| A27 | passed | resource_sources／resource_tags／resource_authenticated 的允许站点单帖、零重定向、超时／大响应／脚本、未知站点零网络、标题解析与人工修正、草稿／迟到保护；蜜柑／Nyaa 自动读取仍为 T11a 可选增强 |

矩阵对应[验收定义](../reference/acceptance.md)与[三个交付门槛](../maintainers/verification.md)。机器证据见 [summary](p5-evidence/summary.json)、[页面回归](p5-evidence/browser-regression.json)与[搜索添加](p5-evidence/browser-search.json)。测试数量只辅助定位，不代替表内行为。

## 观看记录和可移植性

H06 的核心 W 与 H05 辅助合成路径本轮重跑，范围与[原矩阵](h06-core-acceptance-2026-10-28.md)一致。9 个新临时 fixture 场景跑 10 份脚本，包括无 Emby 的页面完整闭环、基线导入、已启用辅助、外部拒绝／未决恢复、人工修正、24+3 分页和冲突草稿。P5 再增加一份独立搜索／资源场景，因此共 11 份脚本。全部页面外部请求被拦截，允许的单一海报 URL 使用本地公开素材响应；未把这些当真实 provider 联调。

core 页面的 v2 下载真实导入新 SQLite，再做活跃 WAL 备份／隔离恢复：3 次观看、当前活跃轮、2018 年修正、全部历史／来源保持，上游请求 0。相同合成下载又在两个架构的镜像里导入、API 导出、重启和备份恢复，比较 `history`／`works`／`preferences`／账户绑定语义，包含 10 条历史记录。旧 P4 临时库的入口升级检查保留评分偏好、生成旧 revision 备份及 manifest；未知 revision 拒绝启动并保留原库。

## 构建、产物与复现

运行代码 `c17bba4`，镜像中包括 `0008_emby_watching`。当前源码的本地 `pnpm build` 和镜像内冻结安装构建均成功；`.dockerignore` 采用源码 allowlist，验收脚本／数据／秘密／旧历史不进入镜像。arm64 与 amd64 镜像 ID、离线 tar 的 SHA-256、执行环境见[发布 manifest](../../deploy/p5/manifest.json)。离线包在本地阶段仅保留于 `/tmp`，后续获准后经 SSH 传输到 NAS并核对；没有发布镜像仓库或 Git 远端。

```bash
(cd backend && UV_CACHE_DIR=/tmp/anitrace-h06-uv-cache uv run --offline --frozen pytest -q)
(cd frontend && pnpm test && pnpm build)
ANITRACE_PLAYWRIGHT_MODULE=/absolute/path/to/playwright node scripts/verify_h06_browser.mjs /tmp/anitrace-p5-new-browser
UV_CACHE_DIR=/tmp/anitrace-h06-uv-cache uv run --offline --project backend --frozen python scripts/verify_h06_recovery.py /tmp/anitrace-p5-new-browser/h06-browser-export.json
docker build --check .
docker build --label org.opencontainers.image.revision=c17bba4 -t anitrace:p5-local .
docker build --platform linux/amd64 --label org.opencontainers.image.revision=c17bba4 -t anitrace:p5-amd64 .
(cd backend && uv run --frozen ../scripts/verify_container.py --image-tag p5-local --seed-json /tmp/anitrace-p5-new-browser/h06-browser-export.json)
(cd backend && DOCKER_DEFAULT_PLATFORM=linux/amd64 uv run --frozen ../scripts/verify_container.py --image-tag p5-amd64 --seed-json /tmp/anitrace-p5-new-browser/h06-browser-export.json)
docker compose --env-file deploy/p5/deployment.env.example -f deploy/p5/compose.yaml config --quiet
uv run --offline --project backend --frozen python scripts/check_docs.py
shellcheck docker/entrypoint.sh
git diff --check
```

runner 默认把截图保留在证据目录，避免重新执行时覆盖历史截图。明确要刷新 H06 的三张仓库截图才设 `ANITRACE_H06_COPY_SCREENSHOTS=true`。本轮 P5 缺图截图另存新名称。

## 自审与限制

- amd64 仿真使 `/proc/comm` 为仿真器名，旧脚本据此把单 worker 误判为失败；改为在进程 `cmdline` 中匹配实际 `uvicorn` 程序参数，仍要求恰好 1 个，没有放宽 worker 数量。两架构按同一脚本验收。
- 新 P5 fixture 的控制路由最初注册在静态 fallback 后，观测请求被遮住；为测试 fixture 增加推迟静态挂载选项，先注册控制路由再挂载。生产路由及业务未改。新增浏览器脚本的按钮名也按实际 UI 修正，原断言保留。
- 升级演练最初将字符串传给接受 `Path` 的迁移配置函数，构造旧库失败；按函数签名修正，只发生在新临时测试目录。保留全部升级／备份断言后重跑。
- 保留既有 Starlette/httpx 弃用警告和 Vite 大 chunk 提示。CI、Python 依赖／基础镜像漏洞扫描、Safari／iOS／屏幕阅读器未执行；前端生产依赖审计的实际状态见 summary，失败获取不能当作无漏洞。
- 同一 Agent 自审，未授权多 Agent，未声明独立审查。没有已知在本轮发现而未处理的业务回归；这不等于所有真实环境均已验证。

## T19 单独状态

| 范围 | 状态与下一步 |
|---|---|
| 真实只读 | 新正式 NAS 实例完整 Bangumi 身份／收藏同步成功：583 作品、在看 1 部，真实写操作 0；既有 Emby 证据见[只读验收](emby-acceptance-2026-10-28.md)，本轮未新增 Emby 请求 |
| 真实 BGM 收藏／章节写入 | not_run；须指定条目／章节、状态及恢复授权，不能从“P5”猜测试对象 |
| Emby 浏览器对象、Webhook、W16 | not_run；不修改真实媒体与通知配置，不要求用户组织固定播放器矩阵 |
| NAS 原机、Ali0 Caddy、公网 | passed；`anitrace.ogas.work` 正式 HTTPS、原生 amd64、权限／重启／实际页面通过，既有 DNS 沿用，没有 DNS 改动或新开公网端口 |
| 正式备份纳管 | 正式库一致性备份／隔离恢复 passed，纳入 Homelab 服务／schedule／migration／备份范围；下一次异机 restic 快照未等待，不能声称远端备份仓已收到新服务快照 |
| Git／推送 | 按委托签名提交并本地整合，最终哈希见交付；未 push、PR、远端 tag 或 release |

T18 本地功能与 T19 已授权的首发门槛均通过，实际范围见[发布快照](../../deploy/p5/README.md)。真实写入和可选联动仍分别为 not_run，不将其伪装成真实写验收。旧本机库与其他未提交工作保留。

## T19 首次正式发布的追加证据

用户确认 `anitrace.ogas.work`，指定本机 `secrets/bangumi-access-token`，明确允许随机初始密码并部署。程序将初始密码写入 Git 忽略的 0600 文件，NAS 只收到 hash 与指定 token，secrets 目录 0700／文件 0600；没有打印值。文件路径缺少 `/` 的输入经仅存在性核对解析，未扫描其他凭据。

Homelab 原目录有用户未提交工作，因此从 `5c9008e` 创建独立 `/tmp/anitrace-homelab-p5`／`codex/anitrace-release`，签名保存配置后经 `scripts/deploy.sh` 脱敏 diff／备份／apply。NAS `/vol1/1000/Dockers/anitrace` 为新目录、独立正式空库，离线 tar SHA-256 与加载后 image ID 逐值匹配。Caddy 与 Glance 原配置无漂移，新增站点校验并热重载、更新书签；现有 DNS 已解析，无 DNS 写入。真实监听只有两个私有 overlay 地址 18080；运行 `1000:1001`、只读根、healthy。

首次真实同步返回 `UPSTREAM_UNAVAILABLE`，保留失败，未切示范或匿名。无 token 的公开接口测试表明 NAS 容器直连为 ConnectError，Mac mini `http://10.1.1.20:7890` 代理为 200。自动审批要求对携带 token 的路由变化单独授权；用户明确允许后，为 Bangumi provider 显式 opt-in，HTTPS 校验保持开启，经同一配置流程应用，完整同步成功。初始检查模式关闭自动同步，身份／完整基线通过后恢复产品默认：启动及每 900 秒只读同步，启动轮实测成功，真实写操作数 0。

公网 API 验收：[脱敏结果](p5-evidence/production-https.json)。未登录集合／时间线／导出／OpenAPI 均 401，错误 Bearer 401；真实登录 cookie 三项标志正确，无 CSRF 和跨 Origin 403；完整只读同步、v2 导出通过，NAS 实际 restart 后原会话、偏好与作品／历史数据相等，再退出后导出 401。此次 restart 约 33 秒，包含容器停止／启动与请求等待，不当性能基准。

实际 Chrome：[脱敏结果](p5-evidence/production-browser.json)。登录→设置已连接→真实在看媒体墙→详情→历史→退出，1440／390／320px 无横向溢出、页面错误 0、业务修改 0；稳定截图已查看，仅留本机私有临时目录，未把私人截图或原始响应放入仓库。首张设置截图过早命中加载帧，补等连接与辅助状态完成后重拍，没有用它证明稳定渲染。

真实数据库：[恢复结果](p5-evidence/production-recovery.json)。通过镜像内离线 CLI 服务对正式库做一致性备份和新文件恢复，583 作品及所有可导出业务语义相等、integrity／外键通过、恢复会话表为空、上游请求 0。第一次检查工具错误查询不存在的 `revoked_at`，按当前恢复契约改为检查 sessions 全空；备份与恢复未覆盖原库。Home 原有 backup.sh 覆盖 `.sqlite3`，excludes 不排除此服务；下一次异机定时快照仍待实际运行，未声称已验证异机保留。

原机日志在 NAS 内部扫描未见错误／常见凭据输出模式，实际优雅退出已观察；不导出原始日志。Caddy 存在既有格式提示（line 2），validate 通过，未顺手格式化全文件。最终三个服务受管理配置 diff 一致，Homelab 文档校验通过。Homelab 已签名至 `45edb66`，因原 main 有其他未提交工作保留独立分支待整合；没有夹带或丢弃用户改动。AniTrace 自身按流程本地整合，最终哈希见交付。两仓均未 push／PR／远端 release。
