# 当前状态

维护信息核对日期：2026-10-29；部署证据截至 2026-10-28，后续本地验收见各行链接。项目已完成 MVP 本地验收及首次正式部署，进入持续使用、反馈和改造阶段。此页是当前快照；旧阶段流水账保存在 [历史状态](archive/status-through-2026-10-28.md)。

## 能力与证据

| 范围 | 已有证据 | 仍未证明／启用 |
|---|---|---|
| Bangumi 前端 | 正式认证、收藏／搜索／详情／五态、偏好／资源；[P5 本地与首发](reviews/p5-release-acceptance-2026-10-28.md) | 真实收藏与章节写入验收未执行，不能把 fake 通过当真实写入通过 |
| 观看记录 | 页面补录、重看、集记录、两层时间线、v2 导出恢复；[H06](reviews/h06-core-acceptance-2026-10-28.md)；无 Emby 也完整可用。集操作轻量浮层、执行反馈与成功收起已有[本地合成浏览器回归](../scripts/verify_episode_feedback_browser.js)；“看到这里”将漏记集统一记为所选时间，保留已有明确日期，见[批量时间回归](../scripts/verify_cumulative_time_browser.js) | 新集操作尚未部署；真实章节写入及可选播放器通知 W16 未验 |
| Emby | 基础正式连接与指定观看身份已接入；[正式只读证据](reviews/emby-production-config-2026-10-28.md)。自动关联具体季／集范围、歧义批量核对、刷新计数／日志和旧记录前置提示经[本地合成验收](reviews/emby-linking-2026-10-29.md)及 [PR #24](https://github.com/ogas1024/AniTrace/pull/24) CI，已合入 main | 自动关联尚未部署；[#9](https://github.com/ogas1024/AniTrace/issues/9) 已完成真实《龙与虎》S01 E01–E25 的隔离只读验收及短名称搜索兼容修复，见[真实报告](reviews/emby-linking-2026-10-29.md#9-真实样本验收与兼容修复)；Webhook／自动采集／Agent 未启用，对象浏览器跳转未验；合成辅助验证不等于真实通知兼容 |
| 数据 | 当前迁移 `0008_emby_watching`，export v2，保留 v1 导入；WAL 备份／隔离恢复有证据 | 未等待异机 restic 下一次定时快照，不声称已实测 |
| 来源 | dmhy 单页标题读取、人工来源／标签保存；资源编辑与共享弹窗的桌面居中／手机底部定位已有[本地合成浏览器回归](../scripts/verify_dialog_position_browser.js)，涵盖长内容、草稿与回焦 | 弹窗定位修复尚未部署；未做真实 Safari／iOS 验证；蜜柑／Nyaa 自动读取仍为候选增强，可粘贴标题 |

这些结论来自链接中的历史验收，本轮维护系统验证与这些历史应用验收分开记录，未接触现用库。新业务改动须重验受影响部分。

## 源码、候选版本与线上分开

| 对象 | 最近核对的事实 |
|---|---|
| 共享源码 | 私有 [ogas1024/AniTrace](https://github.com/ogas1024/AniTrace)，main 经 PR 整合；本轮汇总维护规则、集操作／累计时间及资源弹窗修复，具体提交由整合 PR 与 Git 历史追溯；不等同当前运行镜像 |
| GitHub CI 与 main | PR #24 的当前提交 CI 通过并已合并；自动交付及攒批规则由 [PR #25](https://github.com/ogas1024/AniTrace/pull/25) 交付，当前检查以该 PR 最新提交为准。此前核对 `main-maintenance` active，保留 PR 与必需检查门槛 |
| 候选发布 | `v0.1.0` 仍是 draft，源码 `e3974a7`；[发布流程](https://github.com/ogas1024/AniTrace/actions/runs/40662169243)验过两种原生架构的精确摘要；未发布正式 Release |
| 候选镜像 | 私有 `ghcr.io/ogas1024/anitrace@sha256:3f571e6771745053de1dc9e9fa31b0bd52505533f3fe7ec52d661bf9e7d56748`，本轮未重建或部署 |
| 线上 | 最近验收入口 [anitrace.ogas.work](https://anitrace.ogas.work)；[首发快照](../deploy/p5/README.md)及后续 Emby 配置证据；本轮仅借现有 NAS 容器运行隔离只读验收，没有切换线上应用 |
| GitHub Projects | [看板](https://github.com/users/ogas1024/projects/1)的 10 项 Ready／Doing 漏流转已补齐；本次 #17／#19／#22 关闭后均已原生进入 Done 并回读。#9 真实样本验收已通过，随本批合并关闭并按流程核对 Done；最新状态以远端为准。具体自动化参数与多项目范围仍待核对，详见[接入清单](maintainers/github-rollout.md) |

基础部署的 Bangumi 同步经此前批准的 Mac mini LAN 代理，Mac 离线影响新同步，缓存与历史保留。当前线上 digest 必须在下一次授权部署时重新读取，不能从最新 main 或候选镜像推断。

## 当前维护工作

PR #7 已将编号文档重组为 product／reference／guides／maintainers，压缩入口与 STATUS，保留历史和路径映射，补上递归文档检查并退出重复阶段标签工作流。原改动与检查见 [维护系统验收](reviews/maintenance-system-2026-10-28.md)。

现行维护方法见 [CONTRIBUTING](../CONTRIBUTING.md)：用户选择功能，Agent 按风险决定独立交付或合批，自动完成实现、验证、PR／CI／合并及 Issue／看板收尾；低风险待批提交明确保留位置与交付时机。集操作、资源弹窗及 Emby 关联改进已通过 PR 整合，应用仍待发布。审核／辅助反馈 #17／#19／#22 已结束，#9 已完成真实样本验收，随兼容修复合并关闭；本次未调整看板自动化配置或部署。

## 接下来从哪里选

产品工作从用户本轮明确目标或 [GitHub Issues](https://github.com/ogas1024/AniTrace/issues)／[看板](https://github.com/users/ogas1024/projects/1)选择，不继续扫描旧 P/H/T 阶段。已有新使用反馈；手机入口与 Projects 接入任务也仍 open。从旧文档提取但尚未提交的候选见接入清单；没有自动启动这些工作。
