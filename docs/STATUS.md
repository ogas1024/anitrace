# 当前状态

维护信息核对日期：2026-10-29；部署证据截至 2026-10-29，后续本地验收见各行链接。项目已完成 MVP 本地验收及首次正式部署，进入持续使用、反馈和改造阶段。此页是当前快照；旧阶段流水账保存在 [历史状态](archive/status-through-2026-10-28.md)。

## 能力与证据

| 范围 | 已有证据 | 仍未证明／启用 |
|---|---|---|
| Bangumi 前端 | 正式认证、收藏／搜索／详情／五态、偏好／资源；[P5 本地与首发](reviews/p5-release-acceptance-2026-10-28.md) | 真实收藏与章节写入验收未执行，不能把 fake 通过当真实写入通过 |
| 观看记录 | 页面补录、重看、集记录、两层时间线、v2 导出恢复；[H06](reviews/h06-core-acceptance-2026-10-28.md)；无 Emby 也完整可用。集操作轻量浮层、执行反馈与成功收起已有[本地合成浏览器回归](../scripts/verify_episode_feedback_browser.js)；“看到这里”将漏记集统一记为所选时间，保留已有明确日期，见[批量时间回归](../scripts/verify_cumulative_time_browser.js) | 新集操作已随 v0.2.0 部署；真实章节写入及可选播放器通知 W16 未验 |
| Emby | 基础正式连接与指定观看身份已接入；[正式只读证据](reviews/emby-production-config-2026-10-28.md)。自动关联具体季／集范围、歧义批量核对、刷新计数／日志和旧记录前置提示经[本地合成验收](reviews/emby-linking-2026-10-29.md)及 [PR #24](https://github.com/ogas1024/AniTrace/pull/24) CI，已合入 main | v0.2.0自动关联已部署，但用户否定其收藏驱动与手动分批交互，#9已重开Doing；本轮改为媒体清单驱动、一次完整后台任务，候选v0.3.0尚未部署；[#9](https://github.com/ogas1024/AniTrace/issues/9) 已完成真实《龙与虎》S01 E01–E25 的隔离只读验收及短名称搜索兼容修复，见[真实报告](reviews/emby-linking-2026-10-29.md#9-真实样本验收与兼容修复)；三个观看开关按升级前现有 true 值保留，真实通知兼容仍未验；Agent 未新增启用，对象浏览器跳转未验；合成辅助验证不等于真实通知兼容 |
| 数据 | 当前迁移 `0008_emby_watching`，export v2，保留 v1 导入；WAL 备份／隔离恢复有证据 | 未等待异机 restic 下一次定时快照，不声称已实测 |
| 来源 | dmhy 单页标题读取、人工来源／标签保存；资源编辑与共享弹窗的桌面居中／手机底部定位已有[本地合成浏览器回归](../scripts/verify_dialog_position_browser.js)，涵盖长内容、草稿与回焦 | 弹窗定位修复已随 v0.2.0 部署；未做真实 Safari／iOS 验证；蜜柑／Nyaa 自动读取仍为候选增强，可粘贴标题 |

这些结论来自链接中的历史验收，本轮维护系统验证与这些历史应用验收分开记录，未接触现用库。新业务改动须重验受影响部分。

## 源码、候选版本与线上分开

| 对象 | 最近核对的事实 |
|---|---|
| 共享源码 | 私有 [ogas1024/AniTrace](https://github.com/ogas1024/AniTrace)，main 经 PR 整合；本轮汇总维护规则、集操作／累计时间及资源弹窗修复，具体提交由整合 PR 与 Git 历史追溯；不等同当前运行镜像 |
| GitHub CI 与 main | PR #28 的发布与完整上线规则、PR #29 的受控镜像转运均通过 CI 合入 main；后续纯结果文档不重建应用镜像 |
| 正式发布 | [v0.2.0](https://github.com/ogas1024/AniTrace/releases/tag/v0.2.0)，运行源码 `07e44af`；[发布40865885410](https://github.com/ogas1024/AniTrace/actions/runs/40865885410) 双架构及精确摘要容器验收通过 |
| 正式镜像 | 总摘要 `sha256:8f88634b1eb0d9ec45d022577989bbd585385d40e5c4e006bbb1ca4f5ef671ff`；NAS 固定已核对 amd64 image ID，详见[部署回验](reviews/nas-release-2026-10-29.md) |
| 线上 | [anitrace.ogas.work](https://anitrace.ogas.work) 当前为 `v0.2.0 / 07e44af`，2026-10-29 已切换并回验；609作品、原绑定／来源／历史和现有采集设置保留，健康与认证通过 |
| GitHub Projects | [看板](https://github.com/users/ogas1024/projects/1)的 10 项 Ready／Doing 漏流转已补齐；本次 #17／#19／#22 关闭后均已原生进入 Done 并回读。#9因方向和手动分批问题已重开Doing，待新实现上线回验后结束；最新状态以远端为准。具体自动化参数与多项目范围仍待核对，详见[接入清单](maintainers/github-rollout.md) |

基础部署的 Bangumi 同步经此前批准的 Mac mini LAN 代理，Mac 离线影响新同步，缓存与历史保留。每次后续发布仍须读取实际运行 image ID 与 revision，不能从最新 main 推断已上线。

## 当前维护工作

PR #7 已将编号文档重组为 product／reference／guides／maintainers，压缩入口与 STATUS，保留历史和路径映射，补上递归文档检查并退出重复阶段标签工作流。原改动与检查见 [维护系统验收](reviews/maintenance-system-2026-10-28.md)。

现行维护方法见 [CONTRIBUTING](../CONTRIBUTING.md)：用户选择功能，Agent 按风险决定独立交付或合批，自动完成实现、验证、PR／CI／合并、按批次发布／NAS部署／线上回验及 Issue／看板收尾；低风险待批提交明确保留位置与交付时机。集操作、资源弹窗及 Emby 关联改进已随 v0.2.0 发布部署，并完成线上回验。审核／辅助反馈 #17／#19／#22 已结束，#9 已按用户反馈重新实施媒体库驱动与后台完整扫描；本次通过发布任务 #27 完成 NAS 升级，未调整看板自动化配置。

## 接下来从哪里选

产品工作从用户本轮明确目标或 [GitHub Issues](https://github.com/ogas1024/AniTrace/issues)／[看板](https://github.com/users/ogas1024/projects/1)选择，不继续扫描旧 P/H/T 阶段。已有新使用反馈；手机入口与 Projects 接入任务也仍 open。从旧文档提取但尚未提交的候选见接入清单；没有自动启动这些工作。
