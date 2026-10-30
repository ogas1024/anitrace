# 当前状态

维护信息核对日期：2026-10-30；部署证据截至 2026-10-30，后续本地验收见各行链接。项目已完成 MVP 本地验收及首次正式部署，进入持续使用、反馈和改造阶段。此页是当前快照；旧阶段流水账保存在 [历史状态](archive/status-through-2026-10-28.md)。

## 能力与证据

| 范围 | 已有证据 | 仍未证明／启用 |
|---|---|---|
| Bangumi 前端 | 正式认证、收藏／搜索／详情／五态、偏好／资源；[P5 本地与首发](reviews/p5-release-acceptance-2026-10-28.md) | 真实收藏与章节写入验收未执行，不能把 fake 通过当真实写入通过 |
| 观看记录 | 页面补录、重看、集记录、两层时间线、v2 导出恢复；[H06](reviews/h06-core-acceptance-2026-10-28.md)；无 Emby 也完整可用。集操作轻量浮层、执行反馈与成功收起已有[本地合成浏览器回归](../scripts/verify_episode_feedback_browser.js)；“看到这里”将漏记集统一记为所选时间，保留已有明确日期，见[批量时间回归](../scripts/verify_cumulative_time_browser.js) | 新集操作已随 v0.2.0 部署；真实章节写入及可选播放器通知 W16 未验 |
| Emby | 基础连接及媒体库驱动后台完整扫描可用；v0.3.1修复跨季总集号/复合分部名称，真实《进击的巨人》新增5范围，首季原关系保持；[逐项与上线验收](reviews/emby-seasons-2026-10-30.md) | 最终季前半两集日期不符、后篇缺日期/OAD未强行关联；全库本轮35需确认、18读取资料不一致。观看开关保持原值，通知兼容与对象跳转未验 |
| 数据 | 当前迁移 `0008_emby_watching`，export v2，保留 v1 导入；WAL 备份／隔离恢复有证据 | 未等待异机 restic 下一次定时快照，不声称已实测 |
| 来源 | dmhy 单页标题读取、人工来源／标签保存；资源编辑与共享弹窗的桌面居中／手机底部定位已有[本地合成浏览器回归](../scripts/verify_dialog_position_browser.js)，涵盖长内容、草稿与回焦 | 弹窗定位修复已随 v0.2.0 部署；未做真实 Safari／iOS 验证；蜜柑／Nyaa 自动读取仍为候选增强，可粘贴标题 |

结论按链接区分历史、本地合成、真实隔离副本和生产验收；本轮完整扫描已按授权新增生产媒体关系。新业务改动须重验受影响部分。

## 源码、候选版本与线上分开

| 对象 | 最近核对的事实 |
|---|---|
| 共享源码 | 私有 [ogas1024/AniTrace](https://github.com/ogas1024/AniTrace)，main 经 PR 整合；本轮汇总维护规则、集操作／累计时间及资源弹窗修复，具体提交由整合 PR 与 Git 历史追溯；不等同当前运行镜像 |
| GitHub CI 与 main | PR #33当前提交CI通过并合入main，运行发布源码49f277b；版本选择有基线/类型/理由与增量校验；后续纯结果文档不重建镜像 |
| 正式发布 | [v0.3.1](https://github.com/ogas1024/AniTrace/releases/tag/v0.3.1)，源码 `49f277b3ab62a59690425be88889e5e3d256539a`；[发布40981920283](https://github.com/ogas1024/AniTrace/actions/runs/40981920283)源码/双架构/同摘要容器验收通过；从v0.3.0按修复递增patch |
| 正式镜像 | 总摘要 `sha256:7b9535b564f573a807e4583918b3dd0bdcf9daa9de974b329fe369216aafe3ce`；NAS固定核对后的amd64 image ID，见[部署回执](reviews/nas-v0.3.1-deployment-2026-10-30.json) |
| 线上 | [anitrace.ogas.work](https://anitrace.ogas.work)当前v0.3.1/49f277b；2026-10-30已切换并一次扫描243媒体/60待关联候选，新增7关系；642作品及原90绑定/历史/资源/偏好保留，共97绑定，健康/认证正常 |
| GitHub Projects | [看板](https://github.com/users/ogas1024/projects/1)按整理Ready、开工Doing、生产验收后关闭/Done回读；#9本轮跨季缺口已修复并上线验证，结束状态以远端回读为准；#17/#19/#22及旧发布#27已结束 |

基础部署的 Bangumi 同步经此前批准的 Mac mini LAN 代理，Mac 离线影响新同步，缓存与历史保留。每次后续发布仍须读取实际运行 image ID 与 revision，不能从最新 main 推断已上线。

## 当前维护工作

PR #7 已将编号文档重组为 product／reference／guides／maintainers，压缩入口与 STATUS，保留历史和路径映射，补上递归文档检查并退出重复阶段标签工作流。原改动与检查见 [维护系统验收](reviews/maintenance-system-2026-10-28.md)。

现行维护方法见 [CONTRIBUTING](../CONTRIBUTING.md)：用户选择功能，Agent 按风险决定独立交付或合批，自动完成实现、验证、PR／CI／合并、按批次发布／NAS部署／线上回验及 Issue／看板收尾；低风险待批提交明确保留位置与交付时机。集操作、资源弹窗及 Emby 关联改进已随 v0.2.0 发布部署，并完成线上回验。审核／辅助反馈 #17／#19／#22 已结束；#9的多季/分部缺口已修复，v0.3.1按patch发布并完成生产实际范围回验；原计划已归档，见上述证据。媒体关联的后续调查、通用边界与外部案例验收统一从[固定流程](maintainers/media-linking.md)进入；工具/文档维护不改变现用版本。

## 接下来从哪里选

产品工作从用户本轮明确目标或 [GitHub Issues](https://github.com/ogas1024/AniTrace/issues)／[看板](https://github.com/users/ogas1024/projects/1)选择，不继续扫描旧 P/H/T 阶段。已有新使用反馈；手机入口与 Projects 接入任务也仍 open。从旧文档提取但尚未提交的候选见接入清单；没有自动启动这些工作。
