# 当前状态

Ten0 迁移与 Bangumi 代理设置上线验收更新于 2026-11-25。其他能力的最近核对时间见各项证据。旧阶段记录见[历史状态](archive/status-through-2026-10-28.md)。

## 能力与证据

| 范围 | 已有证据 | 仍未证明／启用 |
|---|---|---|
| 设置 | v0.5.4 可验证并保存、替换或关闭 Bangumi 代理。已有令牌可留空沿用，验证失败保留旧连接与草稿。[代理验收](https://github.com/ogas1024/AniTrace/issues/61#issuecomment-7161659294)。桌面大纲与手机目录分区显示；每个服务集中展示连接、刷新与配置，分区切换保留草稿。[界面约定](reference/ui.md#8-共享控件与图标2026-10-27) · [上线验收](https://github.com/ogas1024/AniTrace/issues/15#issuecomment-7101955116) | 交互在合成账号的 Chromium 中验证；未做真机 Safari 验收或更换生产凭据 |
| Bangumi 前端 | v0.4.0 支持站点评分、收藏更新、名称升降序。已在生产库核对三个主分类各六种排序，612 条有效收藏均有更新时间。[排序验收](https://github.com/ogas1024/AniTrace/issues/10#issuecomment-7079446616)。v0.3.2 搜索新增收藏在空 202 或 204 后立即读回，搜索卡片直接显示已确认状态。未决时可只读核对单部。[修复与验收](https://github.com/ogas1024/AniTrace/pull/43) | 手机尺寸触屏 Chrome 使用合成服务验证，尚无新版真实账号从点击到确认的计时 |
| 观看记录 | 页面补录、重看、集记录、两层时间线、v2 导出恢复；[H06](reviews/h06-core-acceptance-2026-10-28.md)；无 Emby 也完整可用。集操作轻量浮层、执行反馈与成功收起已有[本地合成浏览器回归](../scripts/verify_episode_feedback_browser.js)；“看到这里”将漏记集统一记为所选时间，保留已有明确日期，见[批量时间回归](../scripts/verify_cumulative_time_browser.js) | 新集操作已随 v0.2.0 部署；真实章节写入及可选播放器通知 W16 未验 |
| Emby | 候选 v0.6.0 实施条目级按天关联和 TMDB 补链，进度见 [#64](https://github.com/ogas1024/AniTrace/issues/64)。线上 v0.5.4 的媒体库完整扫描可用；v0.3.1修复跨季总集号/复合分部名称，真实《进击的巨人》新增5范围，首季原关系保持；[逐项与上线验收](reviews/emby-seasons-2026-10-30.md) | 最终季前半两集日期不符、后篇缺日期/OAD未强行关联；全库本轮35需确认、18读取资料不一致。观看开关保持原值，通知兼容与对象跳转未验 |
| TMDB 链接 | 优先使用用户修正、已确认的媒体链接，再按 Bangumi ID 查公开映射。详情下方的当前资源、媒体库和 TMDB 为三个同级区域。TMDB 以紧凑行展示，当前资源和媒体库在其下按内容分配空间。已验证多季换行和手机布局。线上只读核对《归宅部活动记录》指向 TMDB 剧集 54950。本次检查有 98 部沿用媒体绑定，265 部使用公开映射，464 部暂无对应项。 | 映射快照随版本更新；没有唯一对应项时保持空缺 |
| 数据 | 当前迁移 `0010_tmdb_override`，export v2，保留 v1 导入；WAL 备份／隔离恢复有证据 | 未等待异机 restic 下一次定时快照，不声称已实测 |
| 来源 | 已保存的来源链接显示标题和域名，缺标题回退到域名。[资源摘要](https://github.com/ogas1024/AniTrace/issues/16#issuecomment-7079446031)。旧播放记录、原始标题和记录选项等使用整行展开，收起后保留待确认勾选。[展开控件](https://github.com/ogas1024/AniTrace/issues/20#issuecomment-7079447264)。dmhy 单页标题读取、人工来源／标签保存；资源编辑与共享弹窗的桌面居中／手机底部定位已有[本地合成浏览器回归](../scripts/verify_dialog_position_browser.js)，涵盖长内容、草稿与回焦 | 弹窗定位修复已随 v0.2.0 部署；未做真实 Safari／iOS 验证；蜜柑／Nyaa 自动读取仍为候选增强，可粘贴标题 |

2026-10-30 的 Emby 扫描和新增关系见[逐项验收](reviews/emby-seasons-2026-10-30.md)。

## 源码、候选版本与线上分开

| 对象 | 最近核对的事实 |
|---|---|
| 共享源码 | [ogas1024/AniTrace](https://github.com/ogas1024/AniTrace) 的 main 经 PR 整合，线上版本固定至发布源码 |
| GitHub CI 与 main | [代理设置与 latest #62](https://github.com/ogas1024/AniTrace/pull/62) 通过检查并合并 |
| 正式发布 | [v0.5.4](https://github.com/ogas1024/AniTrace/releases/tag/v0.5.4)，源码 `5e90ec9545e0d086ad279451697e60ea4bbd043b`。[双架构容器验收](https://github.com/ogas1024/AniTrace/actions/runs/45564374761) |
| 正式镜像 | [latest 发布回读](https://github.com/ogas1024/AniTrace/actions/runs/45565354947)的索引摘要为 `sha256:db91eed88b8421558bdc101e37aa33657d2ae0c7d89850031ae24eea308ff4d8`。Ten0 使用[amd64 转运回执](https://github.com/ogas1024/AniTrace/actions/runs/45565357161)核验的镜像，实际 image ID 为 `sha256:0959e6b224e0e86c68a55b69c088c757def0a81e13543fe778117e5d4696a866`。直接读取私有包仍需配置 GHCR 权限。 |
| 线上 | [生产设置页](https://anitrace.ogas.host/settings)由 Ten0 提供。切换前后核对 827 部作品、64 条观看记录、98 个媒体绑定及八张业务表摘要；断网副本恢复通过。Emby 匹配原服务器，三个库可读。公网设置页脚本与容器资源一致，匿名配置读取返回 401。 |
| GitHub Projects | [#61](https://github.com/ogas1024/AniTrace/issues/61#issuecomment-7161659294) 已关闭并回读 Done。 |

生产配置和回退记录位于 Homelab 的 `hosts/ten0/anitrace/`（提交 `b192cea`）。Home 保留停写副本。Ten0 可在设置里配置容器可达的 HTTP(S) 代理，回验时 Bangumi 同步显示 `UPSTREAM_UNAVAILABLE`。Emby 通过同机 `media-net` 连接。

## 当前维护工作

PR #7 已将编号文档重组为 product／reference／guides／maintainers，压缩入口与 STATUS，保留历史和路径映射，补上递归文档检查并退出重复阶段标签工作流。原改动与检查见 [维护系统验收](reviews/maintenance-system-2026-10-28.md)。

现行维护方法见 [CONTRIBUTING](../CONTRIBUTING.md)：用户选择功能，Agent 按风险决定独立交付或合批，自动完成实现、验证、PR／CI／合并、按批次发布／NAS部署／线上回验及 Issue／看板收尾；低风险待批提交明确保留位置与交付时机。集操作、资源弹窗及 Emby 关联改进已随 v0.2.0 发布部署，并完成线上回验。审核／辅助反馈 #17／#19／#22 已结束；#9的多季/分部缺口已修复，v0.3.1按patch发布并完成生产实际范围回验；原计划已归档，见上述证据。媒体关联的后续调查、通用边界与外部案例验收统一从[固定流程](maintainers/media-linking.md)进入；工具/文档维护不改变现用版本。

## 接下来从哪里选

产品工作从用户本轮明确目标或 [GitHub Issues](https://github.com/ogas1024/AniTrace/issues)／[看板](https://github.com/users/ogas1024/projects/1)选择，不继续扫描旧 P/H/T 阶段。已有新使用反馈；手机入口与 Projects 接入任务也仍 open。从旧文档提取但尚未提交的候选见接入清单；没有自动启动这些工作。
