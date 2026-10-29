# 当前状态

核对日期：2026-10-28。项目已完成 MVP 本地验收及首次正式部署，进入持续使用、反馈和改造阶段。此页是当前快照；旧阶段流水账保存在 [历史状态](archive/status-through-2026-10-28.md)。

## 能力与证据

| 范围 | 已有证据 | 仍未证明／启用 |
|---|---|---|
| Bangumi 前端 | 正式认证、收藏／搜索／详情／五态、偏好／资源；[P5 本地与首发](reviews/p5-release-acceptance-2026-10-28.md) | 真实收藏与章节写入验收未执行，不能把 fake 通过当真实写入通过 |
| 观看记录 | 页面补录、重看、集记录、两层时间线、v2 导出恢复；[H06](reviews/h06-core-acceptance-2026-10-28.md)；无 Emby 也完整可用。集操作轻量浮层、执行反馈与成功收起已有[本地合成浏览器回归](../scripts/verify_episode_feedback_browser.js)；“看到这里”将漏记集统一记为所选时间，保留已有明确日期，见[批量时间回归](../scripts/verify_cumulative_time_browser.js) | 新集操作尚未部署；真实章节写入及可选播放器通知 W16 未验 |
| Emby | 基础正式连接与指定观看身份已接入；[正式只读证据](reviews/emby-production-config-2026-10-28.md) | Webhook／自动采集／Agent 未启用，对象浏览器跳转未验；合成辅助验证不等于真实通知兼容 |
| 数据 | 当前迁移 `0008_emby_watching`，export v2，保留 v1 导入；WAL 备份／隔离恢复有证据 | 未等待异机 restic 下一次定时快照，不声称已实测 |
| 来源 | dmhy 单页标题读取、人工来源／标签保存；资源编辑与共享弹窗的桌面居中／手机底部定位已有[本地合成浏览器回归](../scripts/verify_dialog_position_browser.js)，涵盖长内容、草稿与回焦 | 弹窗定位修复尚未部署；未做真实 Safari／iOS 验证；蜜柑／Nyaa 自动读取仍为候选增强，可粘贴标题 |

这些结论来自链接中的历史验收，本轮维护系统验证与这些历史应用验收分开记录，未接触现用库。新业务改动须重验受影响部分。

## 源码、候选版本与线上分开

| 对象 | 最近核对的事实 |
|---|---|
| 共享源码基线 | 私有 [ogas1024/AniTrace](https://github.com/ogas1024/AniTrace)，本轮起点 `b43c064`（PR #5 合并）；不等同当前运行镜像 |
| GitHub CI 与 main | 历史 PR #4 全量 CI 通过；2026-10-28 只读查询确认 `main-maintenance` 规则集 active。新文档分支尚未推送，云端未验 |
| 候选发布 | `v0.1.0` 仍是 draft，源码 `e3974a7`；[发布流程](https://github.com/ogas1024/AniTrace/actions/runs/40662169243)验过两种原生架构的精确摘要；未发布正式 Release |
| 候选镜像 | 私有 `ghcr.io/ogas1024/anitrace@sha256:3f571e6771745053de1dc9e9fa31b0bd52505533f3fe7ec52d661bf9e7d56748`，本轮未重建或部署 |
| 线上 | 最近验收入口 [anitrace.ogas.work](https://anitrace.ogas.work)；[首发快照](../deploy/p5/README.md)及后续 Emby 配置证据；本轮没有实时探测或更新线上 |
| GitHub Projects | 本轮只读查询仍缺 `read:project`；尚未建立／核对看板；目标为 Inbox／Ready／Doing／Done 四列，权限补齐前从 Issue／PR 查看信息，不用标签模拟看板 |

基础部署的 Bangumi 同步经此前批准的 Mac mini LAN 代理，Mac 离线影响新同步，缓存与历史保留。当前线上 digest 必须在下一次授权部署时重新读取，不能从最新 main 或候选镜像推断。

## 当前维护工作

本轮将编号文档重组为 product／reference／guides／maintainers，压缩入口与 STATUS，保留历史和路径映射；共享 main 改为 PR 整合，分支按工作目的命名；进度统一为 Project 四列，分类与阶段分开，移除重复阶段标签工作流；递归校验文档／模板和导航入口。具体改动与本轮检查见 [维护系统验收](reviews/maintenance-system-2026-10-28.md)。

已在本地任务分支准备；GitHub 模板／标签配置要经过推送和远端应用才生效。远端剩余具体范围见 [接入清单](maintainers/github-rollout.md)，不把本地文件存在当成远端配置已启用。

## 接下来从哪里选

产品工作从用户本轮明确目标或 [GitHub Issues](https://github.com/ogas1024/AniTrace/issues) 选择，不继续扫描旧 P/H/T 阶段。当前远端未关闭的需求是 [手机反馈入口 #1](https://github.com/ogas1024/AniTrace/issues/1) 与 [Projects #6](https://github.com/ogas1024/AniTrace/issues/6)。从旧文档提取但尚未提交的候选见接入清单；没有自动启动这些工作。
