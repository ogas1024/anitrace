# H00：观看记录开发准备与自审

日期：2026-10-27。用户要求开始准备历史记录／时间线开发。本轮完成现有代码基线核对、官方公开协议调查和核心准备契约；没有实现历史 API／表／页面或改运行数据。顺序执行，同一 Agent 自审，没有独立审查。

## 起点与交付

- Git 起点 `20b13ef`，main 干净；任务分支 `docs/history-development-prep`，不需要额外 worktree。现有 P0–P4 已有本地证据；旧 T18/P5 未完成，与新阶段分开记录。
- `frontend/src/pages/HistoryPage.tsx` 只有占位；现有 `db/models.py` 无基线／轮次／历史表。`Operation` 的数据库 CHECK 仅允许原三种 kind，并限定 collection_write 输入，H02 不能只加 Python 枚举而忘记迁移约束。
- `services/bangumi.py` 已有串行同步／写入、幂等、30 秒预检读回与 uncertain 只读确认；可以复用协议策略，不能把整个 collection write 当作可嵌套持锁调用的通用函数。历史与 provider 协调分别放 services/history 与现有 Bangumi 服务边界，HTTP 不进入数据库写事务。
- `services/portability.py` 当前只接受 export v1、20 MiB 上限；基线导入、JSON 格式转换、恢复后的远端状态基线是三件事，不能把读取旧 v1 当成自动创建历史／同步远端的理由。
- 已固定 [03 章节协议与预算](../reference/integrations.md)、[04 核心 DTO／错误／预览](../reference/api.md#8-h00-核心请求与响应准备契约)、[02 首批模型约束](../reference/architecture.md#h01-首批持久化约束) 和[合成原始协议 fixture](../contracts/bangumi-episodes.fixture.json)。表结构和 v2 机器 Schema 在 H01 与实际实现同期交付，本轮不发布空的运行接口或新配置项。

## 官方核实与尚未核实

公开仓库 `refs/heads/master` 的 `git ls-remote` 返回 `65d29cff2331e08c0110d30d515f7f1b6488f845`；下载该提交 [v0.yaml](https://github.com/bangumi/api/blob/65d29cff2331e08c0110d30d515f7f1b6488f845/open-api/v0.yaml) 后 SHA-256 为 `5a7ddb7ddec132293b1aa08102e6ac63e31b2925574658e927d6f931df2519da`，与已有 P1 来源一致。GitHub commits HTTP API 本轮返回 403，改由公开 Git ref 与固定 raw 文件核对；没有自动寻找凭据或改代理。

明确了章节收藏四态与章节内容类型是两组不同枚举；Episode 列表不保证 subject_id 字段，EpisodeDetail 则要求；列表分页和单集／批量请求体均来自官方定义。fixture 手写合成数据，涵盖四态、正篇／SP／OP、8.5、未知更新时间、可选字段和空 204，不是真实返回，更不是状态写入验收。

官方 PATCH 只说明重算完成度，未保证条目五态不变；不能据此断言支持安全自动写回。H02 必须覆盖写前／写后五态检查、意外变化停用路径和零自动纠正。真实章节读写副作用、完成度／时间字段、权限与同目标行为均 not_run。此项不阻塞本地替身实现、手动保存历史或页面时间线；H06 仍需如实保留真实服务未验范围。Emby 事件／客户端调查留给可选 H05。

## 按可验证结果推进

| 阶段 | 可核对结果与源码入口 | 本地验收重点 |
|---|---|---|
| H01 历史底座 | 新迁移＋models；history 服务／认证 API；v2 Schema／示例／v1 读取器＋portability；最小章节身份读取可在此加入 | W01/W02、手动重复提交 W11、W12、W13 业务安全、W15；无 Emby／无 Bangumi 配置也能补作品完成与日期；跨 work 拒绝；粗日期／撤销／去重往返保真 |
| H02 状态与观看动作 | provider 章节读写＋HTTP fixture；operations 约束迁移、持久意图／组合恢复；同一协调锁下普通五态与观看动作保持不同含义 | W03–W07，回归 A05–A10/A18/A24；远端丢响应／成功后本地中断均零重发；明确本地已存与远端状态 |
| H03 页面闭环 | history API client/types、HistoryPage、WorkPage 的观看区与复用弹窗；本地分页／失效 | W01–W05/W14/W17；1440/390/320px 实际渲染，键盘／失败保草稿，普通标记看过不产生今天的历史 |
| H04 BGM 基线 | 本地快照 preview/apply 与页面预览／补日期；不新增网络导入任务 | W08 BGM、W12/W15/W17；预览过期／历史变化／重启／重复应用；基线只说曾看过，零自动远端写 |
| H06 核心交接 | 无 Emby 页面完整路径、受影响旧 A/P5 回归、v2 导出与 WAL 恢复、自审 | 核心 W 范围逐项证据，真实服务／部署分开；H05 不作为前置 |

H03 与 H04 依任务依赖顺序完成即可，不授权并行 Agent。下一次实际实现从 H01 开始，首批闭环必须连同 v2／恢复可验证后再标完成；现用库升级不包含在本次准备内。

H01 的合成数据至少包含：未知基线、年／月／范围／跨午夜、两轮同集、同日两次独立完成、撤销后同键重放、已取消收藏但有历史、人工标签与原文、已有 Emby 绑定。验证空库及 0004 副本升级，v1→新库默认历史空，v2 两次导出语义一致；恢复撤销会话／清除过期快照且零远端写。另用 1000 部作品／10000 条记录检查 20 MiB 与查询行为，超限明确拒绝，不能取消保护。

## 检查与边界

- 实现前基线：`cd backend && uv run --frozen --offline pytest -q`：**276 passed**，一条既有 Starlette/httpx 弃用警告；测试阻止真实 HTTP。
- 前端基线：`cd frontend && pnpm test`：**28 passed**；`pnpm build` strict／Vite 通过。没有改 UI，本轮不声称执行新功能浏览器验收。
- fixture JSON 语法和 4 项官方 schema 校验通过（收藏分页、章节详情、单集 PUT／批量 PATCH 请求体）；章节枚举、可选 subject_id、8.5／空 204 核对通过，非法枚举拒绝。官方 YAML 由本机 Ruby 标准库转为临时 JSON，使用现有 jsonschema 校验相关 schema，不新增依赖。文档检查通过：v1 Schema、5 合法／17 非法样例、292 本地链接；另核对本记录 4 个本地链接和两个时区例子，diff 检查通过。协议样本校验不证明章节业务已实现；W01–W17 仍未执行。
- 没有读取秘密、现用数据库或 `.recovery/`；没有新增依赖、应用配置、迁移或 v2 格式，也未连接真实账户、写 Bangumi/Emby/115、修改 Homelab、部署或推送。只获取官方公开代码资料；本地检查使用原有自动化与合成临时数据。
