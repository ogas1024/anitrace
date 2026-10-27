# H04：Bangumi 历史基线与自审

2026-10-27。用户授权开始 H04；起点 `270df76`，任务分支 `codex/h04-bangumi-baseline`。顺序执行，同一 Agent 自审，没有独立审查。交付 W08 的 BGM 基线、W12 的人工修正／撤销抑制、W15 迁移恢复及 W17 的无 Emby 初始化部分；不宣称 H06 总体验收完成。

## 用户现在能做什么

设置页「过去看过」预览最近成功的本地完整 Bangumi 收藏快照，逐项显示新增／保留／已有观看记录，默认 24 项，可加载后续页。确认才整体保存日期未知的“曾看过”基线；原有人工日期、整部完成和撤销依据保留，不增加轮次或刷数。成功后可去日期未知的总时间线，或从作品历程的事件更多入口修正为年／月／日期等精度。

预览有效 15 分钟，账户、完整收藏或本地历史变化后拒绝旧预览。刷新不自动应用候选，也不重放未决请求；丢响应后显示“确认上次导入结果”，显式以原 preview_id／Idempotency-Key 取回回执。重复预览再应用不新增，换键应用已用预览返回原导入的 unchanged。

## 实现边界

- [history_imports](../../backend/app/services/history_imports.py) 只查询本地收藏／历史，不调用 provider、章节读取器或任何外站。同步身份无效／恢复未重建时 SYNC_REQUIRED；预览超过 10000 候选整体拒绝。
- [认证路由](../../backend/app/api/history.py) 发布 POST history/imports 与 GET history/imports/{preview_id}；严格判别 preview/apply，禁止客户端传候选或日期。preview 无业务写入、不要求幂等键；apply 必须提供。浏览器 CSRF、session／Agent Bearer 沿正式入口，Emby 分支拒绝。
- 新迁移 [0007](../../backend/migrations/versions/0007_history_imports.py) 仅增四表。预览保存冻结摘要、身份／收藏／历史指纹；BEGIN IMMEDIATE 在短本地事务中重新核验并整体发布基线、导入身份和回执。任意失败整笔回滚；并发同键得到同结果。收藏／历史接口共用请求键冲突保护。
- `history_import_identities` 是 `(Bangumi account,work)` 永久唯一抑制，来源固定为本模块的 bangumi_baseline。已有完成记录即使已撤销也不另造基线；已覆盖项在导入时保留身份，后续修正／撤销不会被重导入覆盖。
- [v2 Schema](../contracts/export-v2.schema.json)／[示例](../contracts/export-v2.example.json) 同期扩展 imports、import_identities、import_requests；旧 v1／旧 v2 缺字段时为空。JSON 不导出未应用预览，SQLite 恢复也清除预览并失效同步身份；成功回执和抑制仍可恢复，原键优先读取不受过期／未同步影响。既有固定旧历史样本未重生成。
- 设置组件复用当前 Button／tokens；前端校验预览计数、候选形状与分页、保存回执，未读懂的响应不展示成功。sessionStorage 仅保留待确认的 preview_id／请求键，服务端回执才是事实依据；无法使用浏览器存储时服务端仍去重。

## 自动化证据

- [H04 后端测试](../../backend/tests/test_history_imports.py)：**20 passed**。包括未知日期、零刷数、补日期保来源、已有人工日期、有效／撤销完成抑制、分页 24+8、快照／历史／身份／再次同步失效、过期、恢复前同步要求、同键／换键、跨接口请求键冲突、认证／CSRF／严格输入、并发与第二行写入故障整体回滚、JSON／SQLite 恢复、0006 副本升级。
- 同套件实测 **10001** 候选返回 HISTORY_LIMIT_EXCEEDED；**10000** 候选预览完整计数、只返回首 24 项，整体应用生成 10000 基线／身份，导出及完整语义校验通过。没有逐作品章节请求。
- 前端 **49 passed**（新增 4 项）：已落盘丢响应、模块重载保留原键／输入、错误／非法回执、预览分页／CSRF、非法候选计数拒绝。strict TypeScript／Vite 构建通过；约 663 kB 初始 JS 的既有大 chunk 提示保留，没有通过提高警告阈值掩盖。
- 完整后端 **431 passed**（一条既有 Starlette/httpx 弃用警告）；回归包含既有 0004 先备份升级、WAL 恢复、旧 v1／v2、固定历史样本与状态写入保护。迁移版本断言由 0006 更新为新 head 0007，未放宽业务断言。

复现命令（项目根目录）：

```bash
(cd backend && UV_CACHE_DIR=/tmp/anitrace-h04-uv-cache uv run --offline --frozen pytest -q)
(cd frontend && pnpm test && pnpm build)
UV_CACHE_DIR=/tmp/anitrace-h04-uv-cache uv run --project backend --offline --frozen python scripts/check_docs.py
node --check scripts/verify_h04_browser.js
git diff --check
```

## 浏览器证据

[独立 fixture](../../backend/tests/ui_h04_fixture.py) 基于原合成 fixture，启动即创建新的 production 身份临时库；固定 18005、synthetic 登录、fake Bangumi，Emby 未配置、无绑定。使用最终生产构建及 [完整验收脚本](../../scripts/verify_h04_browser.js)，不向原 18003 体验库写测试数据。

- 30 候选：29 新增／1 已有历史，首 24／后 6；过期拒绝、重新预览、确认时不偷偷换候选。
- 服务端已落盘后在浏览器层丢弃响应：只发一次；刷新不 POST；键盘 Enter 显式恢复，原 key／body 相同；成功回执恢复 29／0／1。再导入 0 新增／30 保留。
- 预览、分页、过期、应用和恢复之间 fake 上游请求／写入计数均增量 **0**。访问作品后仅 fake 章节读取，不把这部分算作导入网络开销。
- 总时间线与作品未知基线可读；经页面修正为 **2018 年**，来源仍为 bangumi_baseline，viewings.total 仍为 **0**。
- **1440／390／320px** 均无横向溢出，长标题换行。浅色＋reduced-motion 的 320px 预览及操作可用；无新运动效果需要宣称帧率验收。查看了[桌面深色](../ui-h04-import-desktop.png)、[手机深色](../ui-h04-import-mobile.png)、[窄屏浅色](../ui-h04-import-light.png)实际渲染。未做真实 Safari／iOS 或屏幕阅读器测试。

启动复现：先构建 frontend，再运行 `cd backend && UV_CACHE_DIR=/tmp/anitrace-h04-uv-cache uv run --offline --frozen python tests/ui_h04_fixture.py`，在 Playwright 新合成会话执行脚本。每次重新启动生成新临时库；不要将 fixture 当成正式服务。

## 自审结论与未执行项

核对了零外部调用、快照冻结、过期及身份漂移、同键回执优先、不同键原预览恢复、整体事务失败、撤销不复活、导出关联／请求键冲突、恢复不重放和无 Emby 页面入口。人工修正只更新基线时间／revision，不改来源／次数。过期预览释放候选正文但保留小型过期身份，不作为历史或待发送任务。

只改本地源码／契约／合成测试，新增迁移没有应用到现用正式／demo 或原 18003 体验库。未读取真实凭据或退役代码，未做真实只读／写入、Emby／115／NAS／Homelab／Caddy／DNS 修改、Docker 重建、部署、push 或远端 PR。H06 核心矩阵与可选 H05、旧 P5 保持后续任务，真实章节副作用不因本轮通过而视为已验。本地签名提交／整合按已委托流程完成，哈希见交付消息。
