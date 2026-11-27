# 当前状态

媒体关联任务与 Ten0 上线验收更新于 2026-11-27。其他能力的最近核对时间见各项证据。旧阶段记录见[历史状态](archive/status-through-2026-10-28.md)。

## 能力与证据

| 范围 | 已有证据 | 仍未证明／启用 |
|---|---|---|
| 设置 | v0.5.4 可验证并保存、替换或关闭 Bangumi 代理。已有令牌可留空沿用，验证失败保留旧连接与草稿。[代理验收](https://github.com/ogas1024/AniTrace/issues/61#issuecomment-7161659294)。桌面大纲与手机目录分区显示；每个服务集中展示连接、刷新与配置，分区切换保留草稿。[界面约定](reference/ui.md#8-共享控件与图标2026-10-27) · [上线验收](https://github.com/ogas1024/AniTrace/issues/15#issuecomment-7101955116) | 交互在合成账号的 Chromium 中验证；未做真机 Safari 验收或更换生产凭据 |
| Bangumi 前端 | v0.4.0 支持站点评分、收藏更新、名称升降序。已在生产库核对三个主分类各六种排序，612 条有效收藏均有更新时间。[排序验收](https://github.com/ogas1024/AniTrace/issues/10#issuecomment-7079446616)。v0.3.2 搜索新增收藏在空 202 或 204 后立即读回，搜索卡片直接显示已确认状态。未决时可只读核对单部。[修复与验收](https://github.com/ogas1024/AniTrace/pull/43) | 手机尺寸触屏 Chrome 使用合成服务验证，尚无新版真实账号从点击到确认的计时 |
| 观看记录 | 页面补录、重看、集记录、两层时间线、v2 导出恢复；[H06](reviews/h06-core-acceptance-2026-10-28.md)；无 Emby 也完整可用。集操作轻量浮层、执行反馈与成功收起已有[本地合成浏览器回归](../scripts/verify_episode_feedback_browser.js)；“看到这里”将漏记集统一记为所选时间，保留已有明确日期，见[批量时间回归](../scripts/verify_cumulative_time_browser.js) | 新集操作已随 v0.2.0 部署；真实章节写入及可选播放器通知 W16 未验 |
| Emby | 「自动关联媒体」按天运行，按 Bangumi 条目分别判定季和分部。生产首次扫描 244 个媒体条目，原有 98 个关系均确认有资源，新增 5 个关联。[上线回验](https://github.com/ogas1024/AniTrace/issues/64#issuecomment-7212431382) | 本轮另有 50 个候选上游不可读、2 个并发忙、2 个分页不一致，保留待下轮重查。两个失败样本随后只读重算能确认具体季。 |
| TMDB 链接 | 在设置中独立运行「补全 TMDB 链接」，可设置 1–365 天间隔。沿用人工修正和已确认媒体身份，也按 Bangumi ID 查公开映射。生产首轮核对 615 部有效收藏，331 部有链接，284 部待补全。 | 快照随版本更新；官方搜索可选，生产保持关闭。 |
| 数据 | 现用迁移为 `0011_association_jobs`，沿用 export v2 和 v1 导入。升级前一致性备份做过隔离恢复，上线后核对 SQLite 完整性及外键，原有 829 部作品、98 个媒体关系、65 条观看记录和 7 条资源备注均保留。 | 异机 restic 恢复未在本次重测。 |
| 来源 | 已保存的来源链接显示标题和域名，缺标题回退到域名。[资源摘要](https://github.com/ogas1024/AniTrace/issues/16#issuecomment-7079446031)。旧播放记录、原始标题和记录选项等使用整行展开，收起后保留待确认勾选。[展开控件](https://github.com/ogas1024/AniTrace/issues/20#issuecomment-7079447264)。dmhy 单页标题读取、人工来源／标签保存；资源编辑与共享弹窗的桌面居中／手机底部定位已有[本地合成浏览器回归](../scripts/verify_dialog_position_browser.js)，涵盖长内容、草稿与回焦 | 弹窗定位修复已随 v0.2.0 部署；未做真实 Safari／iOS 验证；蜜柑／Nyaa 自动读取仍为候选增强，可粘贴标题 |

2026-10-30 的 Emby 扫描和新增关系见[逐项验收](reviews/emby-seasons-2026-10-30.md)。

## 源码、候选版本与线上分开

| 对象 | 最近核对的事实 |
|---|---|
| 共享源码 | [ogas1024/AniTrace](https://github.com/ogas1024/AniTrace) 的 main 经 PR 整合，线上版本固定至发布源码 |
| GitHub CI 与 main | [条目关联任务 #65](https://github.com/ogas1024/AniTrace/pull/65) 和 [应用图标 #66](https://github.com/ogas1024/AniTrace/pull/66) 均已通过 CI 并合并。 |
| 正式发布 | [v0.6.1](https://github.com/ogas1024/AniTrace/releases/tag/v0.6.1)，源码 `c875a5021197ab34e22a1512b6a5e10ba6f0f594`。[双架构容器验收](https://github.com/ogas1024/AniTrace/actions/runs/45929840647) |
| 正式镜像 | [latest 回读](https://github.com/ogas1024/AniTrace/actions/runs/45930626281) 的索引为 `sha256:9da9f05ba0d32c80d94f0375b8cdc6f7219c07445247a5d5285b71dc9907dad0`。Ten0 通过 Compose 直接拉取，运行镜像 ID 为 `sha256:fee6be02a2bf620be3dcc0c579488ab756d3f2751f75aaf4dc57bb431599dde5`。 |
| 线上 | [Ten0 正式设置页](https://anitrace.ogas.host/settings) 健康检查通过，任务接口匿名访问返回 401。登录页、页首与标签页共用图标，公网 PNG 与仓库原图逐字节相同。切换至图标版后 103 个媒体关联及两项任务结果均保留。 |
| GitHub Projects | [#64](https://github.com/ogas1024/AniTrace/issues/64#issuecomment-7212431382) 已关闭并回读 Done。 |

生产配置由 Homelab 的 `hosts/ten0/anitrace/` 维护。Ten0 保留 v0.5.4、v0.6.0 回退镜像，以及 `/data/backups/pre-v060-issue64.sqlite3` 和 `/data/backups/pre-v061-icon.sqlite3` 一致性备份。Emby 通过同机 `media-net` 连接。

## 当前维护工作

PR #7 已将编号文档重组为 product／reference／guides／maintainers，压缩入口与 STATUS，保留历史和路径映射，补上递归文档检查并退出重复阶段标签工作流。原改动与检查见 [维护系统验收](reviews/maintenance-system-2026-10-28.md)。

现行维护方法见 [CONTRIBUTING](../CONTRIBUTING.md)：用户选择功能，Agent 按风险决定独立交付或合批，自动完成实现、验证、PR／CI／合并、按批次发布／Ten0 部署／线上回验及 Issue／看板收尾；低风险待批提交明确保留位置与交付时机。集操作、资源弹窗及 Emby 关联改进已随 v0.2.0 发布部署，并完成线上回验。审核／辅助反馈 #17／#19／#22 已结束；#9的多季/分部缺口已修复，v0.3.1按patch发布并完成生产实际范围回验；原计划已归档，见上述证据。媒体关联的后续调查、通用边界与外部案例验收统一从[固定流程](maintainers/media-linking.md)进入；工具/文档维护不改变现用版本。

## 接下来从哪里选

产品工作从用户本轮明确目标或 [GitHub Issues](https://github.com/ogas1024/AniTrace/issues)／[看板](https://github.com/users/ogas1024/projects/1)选择，不继续扫描旧 P/H/T 阶段。已有新使用反馈；手机入口与 Projects 接入任务也仍 open。从旧文档提取但尚未提交的候选见接入清单；没有自动启动这些工作。
