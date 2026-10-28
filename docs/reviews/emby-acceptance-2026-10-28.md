# Emby 已配置环境与真实只读验收

2026-10-28。起点 `8c0d6a5`，任务分支 `codex/emby-acceptance`。用户明确选择“真实 Emby 只读联调＋本地完整验收”，并指定读取 `ogas` 账号。**真实只读链路 passed；本地完整自动记录／页面／恢复链路 passed。** 本轮同一 Agent 顺序执行与自审，无独立审查。

## 真实 Emby 只读结果

[可复现程序](../../scripts/verify_emby_readonly.py)由后端消费既有显式配置引用，不输出凭据、账号／媒体 ID、服务器地址、媒体路径或原始响应。程序创建权限 0700 的全新临时目录和正式身份 SQLite，使用合成 AniTrace Bearer；不读取、升级或写入现用数据库。

- 身份与范围：真实 Emby 可连接，3 个逻辑媒体库可读。先仅查服务器、库与可选用户，用户指定账号后再核对指定用户媒体；没有选择其他账号作为观看来源。
- 沿已有[多季核对](p3-multiseason-readonly-2026-10-26.md)中的《进击的巨人》公开对应关系，重新读取实际系列 TMDB=1429、第 1 季和其中 **25 个实际媒体**。本轮只选 S01E01，读取 Bangumi subject=55770 的公开正篇章节列表，使用真实 chapter ID，不按缓存数字猜 ID。
- 走当前正式 REST：媒体候选→具体季→临时绑定→`emby-watch-items`→指定用户单集摘要→临时章节映射→`source=emby` 旧已看预览→读取冻结预览，全部成功。本地绑定／映射只在新临时验收库中，不是永久确认或远端写入。
- 指定用户条目通过 Type／ServerId／实际媒体描述校验；当前 `UserData` 包含 `Played/PlayCount/LastPlayedDate/PlaybackPositionTicks`，当前 DTO 能读取。旧已看预览返回 **1 个候选**。不把这些字段当作可靠完成时间或完整播放证据，**未应用导入、未创建历史或待确认证据**。
- 正式检查共 **90 个 Emby GET＋1 个公开 Bangumi GET**；之前连接／用户选择另有 **3 个 Emby GET**。请求钩子限制方法、协议／主机／端口、路径与请求预算；不跟随重定向，不访问流、播放、扫描或文件。**远端写入 0**，没有读取 Bangumi 私人收藏或章节状态。
- 临时采集开关保持关闭，真实 Webhook 秘密未配置；未改真实 Emby／正式配置／NAS／Caddy。不能从这次只读成功推断真实通知已能到达 AniTrace。

接口依据：[官方用户查询](https://dev.emby.media/reference/RestAPI/UserService.html)、[指定用户条目](https://dev.emby.media/reference/RestAPI/UserLibraryService/getUsersByUseridItemsById.html)。实际摘要只证明字段可读，可靠完成仍须满足 [H05](../reference/emby-watching.md) 的证据规则。

## 已配置 Emby 的本地完整闭环

[新 fixture](../../backend/tests/ui_emby_acceptance_fixture.py)使用正式身份临时库、fake Bangumi／Emby、明确单集映射和已开启的三个开关。为了有界重演十分钟播放，fixture 提供日期明确的既有观看轮次，播放样本固定为 2026-10-01；不是让用户真实播放或修改日期。通知通过 ASGI HTTP 客户端进入**实际独立来源认证路由与 BackgroundTasks**，没有直接替换采集业务函数。

[浏览器脚本](../../scripts/verify_emby_enabled_browser.js)通过：

1. 设置中确认采集、可靠完成自动入账、自动集同步均已开启。发送完整开始／进度／停止序列后，1 条 `coverage_v1` 记录自动保存，待确认数为 0；章节写回 1 次，条目仍在看，当前轮次未结束，Emby 写入 0。
2. 相同停止通知返回原证据，provider 请求及写入增量均为 0。页面实际显示 Emby 来源、观看日期与录入日期；[桌面](../ui-emby-auto-record-desktop.png)和[手机](../ui-emby-auto-record-mobile.png)已查看。
3. 在页面将自动记录修正为 2018 年，来源仍是 Emby；重复通知不覆盖日期。随后页面撤销误记，重放不复活记录。
4. Emby 仍开启时，页面暂停→继续沿用原轮次；手动完成→再次观看开启新轮。模拟 Emby 503，停止证据待确认，页面仍可独立补录，最终本地观看总数为 3。
5. 关闭采集后仍可识别已有证据；页面下载 v2 JSON，保留明确映射、规范化证据、人工修正和撤销依据。时间线在 1440／390／320px 均无横向溢出；[失联后补录](../ui-emby-enabled-mobile.png)已查看。

[下载恢复程序](../../scripts/verify_emby_recovery.py)将浏览器下载文件实际导入新库，再保留活跃 WAL 写入进行 backup／隔离 restore；历史、当前来源备注与偏好保真。JSON 和 SQLite 两种恢复实例均默认关闭采集，重新发送原停止通知仍为 duplicate，记录集合不变、误记不复活，观看总数仍为 3，外部 HTTP 请求为 0。

## 自动检查与自审

- 本轮共 **81 passed**：`test_emby_watching.py`、`test_h06_core.py`、`test_emby_real_shapes.py` 为 51 项；`test_emby.py` 为 30 项。覆盖映射／拆季范围／SP 与合并文件、正常与弱证据、同日重看、迟到归轮、人工保护、来源鉴权、HTTP 异常／重建／身份变化、失败保留、自动章节拒绝／丢响应／副作用、导入及 JSON／SQLite 恢复。自动套件继续拒绝真实外部 HTTP。
- 新浏览器与下载恢复通过；Python／JavaScript 语法、文档／Schema、diff 检查通过。保留既有 Starlette/httpx 弃用警告。生产前后端、API、数据库结构及依赖均未修改，因此未重复无改动的前端构建或完整 471 项套件；上一轮结果仍保留原日期和范围。
- 新 fixture 的章节快照先于映射初始化；观测控制改用独立 POST，避开既有静态页 GET 兜底。它们是验收工具问题，原业务断言保持。未通过删除断言或改生产逻辑制造通过。
- 自审核对真实程序的出站 GET 守卫、固定来源、无原始异常输出；核对合成客户端与真实程序相互独立、采集入口没有沿用浏览器 cookie、恢复没有连接真实服务。未发现需要修改生产逻辑的缺陷。
- [机器证据](emby-acceptance-evidence-2026-10-28.json)仅含聚合结果、合成浏览器返回值与当前验收源码摘要；真实导出和临时数据库未进入仓库。

## 复现与剩余边界

项目根目录执行本地验收：

```bash
(cd backend && UV_CACHE_DIR=/tmp/anitrace-h06-uv-cache uv run --offline --frozen pytest -q tests/test_emby_watching.py tests/test_h06_core.py tests/test_emby_real_shapes.py tests/test_emby.py)
ANITRACE_H06_SUITES=emby-enabled ANITRACE_PLAYWRIGHT_MODULE=/absolute/path/to/playwright node scripts/verify_h06_browser.mjs /tmp/anitrace-emby-new-evidence
UV_CACHE_DIR=/tmp/anitrace-h06-uv-cache uv run --offline --project backend --frozen python scripts/verify_emby_recovery.py /tmp/anitrace-emby-new-evidence/emby-enabled-export.json
UV_CACHE_DIR=/tmp/anitrace-h06-uv-cache uv run --offline --project backend --frozen python scripts/check_docs.py
```

真实检查需另外获得只读授权，并在 `backend` 中按现有运行手册加载显式配置后执行 `uv run --frozen python ../scripts/verify_emby_readonly.py --user-name <已确认账号> --output <新的脱敏报告路径>`。此程序会真实访问服务器；不放进默认 pytest／浏览器套件，不自动寻找凭据。报告路径与临时库相互独立；不要提交私有库或原始导出。

真实 Webhook 配置、实际发送 payload／header、真实播放器通知／覆盖密度、真实 Bangumi 章节写入、Emby 浏览器对象跳转、播放能力、Docker 重建、部署、CI／扫描、push／远端 PR 均 **not_run**。W16 仍未进行实际播放器观察。当前结论是“真实只读链路可用＋本地完整自动记录闭环通过”，尚未启用真实自动采集。没有改正式账号／库范围／秘密引用，也没有升级现用数据库；本地签名提交与整合结果见交付消息。
