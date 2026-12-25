# 当前状态（历史快照）

> 注：自 2026-12-25 起，AniTrace 已对齐 MarkHub 轻量化工作流（见 [docs/workflow.md](workflow.md)），不再每轮强制更新本文件。当前最新进度以 GitHub Issues、PR 和 Releases 为准。

移动端搜索栏修复已于 2026-12-08 随 v0.6.6 在 Ten0 上线。其他能力的最近核对时间见各项证据。旧阶段记录见[历史状态](archive/status-through-2026-10-28.md)。

## 能力与证据

| 范围 | 已有证据 | 仍未证明／启用 |
|---|---|---|
| 设置 | v0.5.4 可验证并保存、替换或关闭 Bangumi 代理。已有令牌可留空沿用，验证失败保留旧连接与草稿。[代理验收](https://github.com/ogas1024/anitrace/issues/61#issuecomment-7161659294)。桌面大纲与手机目录分区显示；每个服务集中展示连接、刷新与配置，分区切换保留草稿。[界面约定](reference/ui.md#8-共享控件与图标2026-10-27) · [上线验收](https://github.com/ogas1024/anitrace/issues/15#issuecomment-7101955116) | 交互在合成账号的 Chromium 中验证；未做真机 Safari 验收或更换生产凭据 |
| Bangumi 前端 | v0.4.0 支持站点评分、收藏更新、名称升降序。已在生产库核对三个主分类各六种排序，612 条有效收藏均有更新时间。[排序验收](https://github.com/ogas1024/anitrace/issues/10#issuecomment-7079446616)。v0.6.2 支持在全量扫描读取分页时加入想看和切换状态。搜索卡片在收到确认回执后更新，未决可只读核对。合成手机测试中收到回执后 27 毫秒显示新状态。[并发和浏览器验收](https://github.com/ogas1024/anitrace/pull/70)ãv0.6.5 给五态修改分配 12 秒上游预算，单次只读尝试最多 4 秒，增加按操作记录的上游耗时。合成超时场景覆盖零写失败与写后未决只读确认。[收藏超时修复](https://github.com/ogas1024/anitrace/pull/79) | 手机尺寸触屏 Chrome 使用合成服务验证，尚无新版真实账号从点击到确认的计时 |
| 搜索 | v0.6.6 的手机搜索栏随可见区域移动，提交后收起键盘。Chrome 合成回归覆盖视口缩小和平移、无结果后改词重搜及桌面快捷键。[修复与验收](https://github.com/ogas1024/anitrace/pull/82) | 手机原生软键盘未实测 |
| 观看记录 | 页面补录、重看、集记录、两层时间线、v2 导出恢复；[H06](reviews/h06-core-acceptance-2026-10-28.md)；无 Emby 也完整可用。集操作轻量浮层、执行反馈与成功收起已有[本地合成浏览器回归](../scripts/verify_episode_feedback_browser.js)；“看到这里”将漏记集统一记为所选时间，保留已有明确日期，见[批量时间回归](../scripts/verify_cumulative_time_browser.js) | v0.6.2 新鲜快照优先核对单集。Ten0 用已有连接实测真实目标集 GET 为 449 毫秒（单次）；真实账号写入耗时与可选播放器通知 W16 未验 |
| Emby | 「自动关联媒体」按天运行，按 Bangumi 条目分别判定季和分部。生产首次扫描 244 个媒体条目，原有 98 个关系均确认有资源，新增 5 个关联。[上线回验](https://github.com/ogas1024/anitrace/issues/64#issuecomment-7212431382) | 本轮另有 50 个候选上游不可读、2 个并发忙、2 个分页不一致，保留待下轮重查。两个失败样本随后只读重算能确认具体季。 |
| TMDB 链接 | 在设置中独立运行「补全 TMDB 链接」，可设置 1–365 天间隔。沿用人工修正和已确认媒体身份，也按 Bangumi ID 查公开映射。生产首轮核对 615 部有效收藏，331 部有链接，284 部待补全。 | 快照随版本更新；官方搜索可选，生产保持关闭。 |
| 数据 | 现用迁移为 `0011_association_jobs`，沿用 export v2 和 v1 导入。升级前一致性备份做过隔离恢复，上线后核对 SQLite 完整性及外键，v0.6.2 切换前后 926 部作品、121 个媒体关系、66 条观看记录和 7 条资源备注数量一致。 | 异机 restic 恢复未在本次重测。 |
| 来源 | v0.6.4 可从「当前资源」按条目名直达动漫花园、蜜柑计划搜索。[上线回验](https://github.com/ogas1024/anitrace/pull/76#issuecomment-7333373525)。v0.6.3 支持 DMHY 帖子、蜜柑两域名单集页的标题读取及标签建议。Ten0 的正式容器经媒体代理读取实际样本，DMHY 得到 720p、蜜柑两域名均得到 1080p。[上线回验](https://github.com/ogas1024/anitrace/pull/73#issuecomment-7256110176)。已保存的来源显示标题和域名，缺标题回退到域名。[资源摘要](https://github.com/ogas1024/anitrace/issues/16#issuecomment-7079446031) | Nyaa 和其它来源可粘贴标题。资源编辑的[合成浏览器回归](../scripts/verify_dialog_position_browser.js)覆盖桌面和手机尺寸，真实 Safari／iOS 未验。 |

2026-10-30 的 Emby 扫描和新增关系见[逐项验收](reviews/emby-seasons-2026-10-30.md)。

## 源码、候选版本与线上分开

| 对象 | 最近核对的事实 |
|---|---|
| 共享源码 | [ogas1024/anitrace](https://github.com/ogas1024/anitrace) 的 main 经 PR 整合，线上版本固定至发布源码 |
| GitHub CI 与 main | [手机搜索栏修复 #82](https://github.com/ogas1024/anitrace/pull/82) 通过 CI 并合并。 |
| 正式发布 | [v0.6.6](https://github.com/ogas1024/anitrace/releases/tag/v0.6.6)，源码 `7cfddf9652d2e9843404961e95d1094ca8f94412`。[双架构容器验收](https://github.com/ogas1024/anitrace/actions/runs/48076333844) |
| 正式镜像 | [latest 回读](https://github.com/ogas1024/anitrace/actions/runs/48077874130)的索引为 `sha256:fe5640b704812106e00e2210a52a1c29a3d76ae093b23377a77fc020ab663868`。Ten0 使用[验后转运包](https://github.com/ogas1024/anitrace/actions/runs/48077879608)，运行镜像 ID 为 `sha256:24476b97efd9a81ffdd47dba05a6549595d83ac21817e813ea5d5824c59cd91f`。 |
| 线上 | [正式搜索页](https://anitrace.ogas.host/search)加载的 JS 与 CSS 均和新版容器内的文件摘要一致，健康检查通过，匿名搜索 API 返回 401。 |
| GitHub Projects | [#64](https://github.com/ogas1024/anitrace/issues/64#issuecomment-7212431382) 已关闭并回读 Done。 |

生产配置由 Homelab 的 `hosts/ten0/anitrace/` 维护。资源读取经 `media-proxy:8888` 和 Mac Mihomo 出站，Emby 通过同机 `media-net` 连接。本次保留 `anitrace-rollback:v0.6.5-mobile-search-20261208T141039Z`、原 Compose 和一致性快照 `/data/backups/pre-v066-mobile-search-20261208T141039Z.sqlite3`。新版镜像在无网络环境中恢复副本，六张业务表与快照逐行一致。生产库通过完整性和外键检查，复核了已有观看轮次、观看记录、来源备注和媒体关系。

## 当前维护工作

PR #7 已将编号文档重组为 product／reference／guides／maintainers，压缩入口与 STATUS，保留历史和路径映射，补上递归文档检查并退出重复阶段标签工作流。原改动与检查见 [维护系统验收](reviews/maintenance-system-2026-10-28.md)。

现行维护方法见 [CONTRIBUTING](../CONTRIBUTING.md)：用户选择功能，Agent 按风险决定独立交付或合批，自动完成实现、验证、PR／CI／合并、按批次发布／Ten0 部署／线上回验及 Issue／看板收尾；低风险待批提交明确保留位置与交付时机。集操作、资源弹窗及 Emby 关联改进已随 v0.2.0 发布部署，并完成线上回验。审核／辅助反馈 #17／#19／#22 已结束；#9的多季/分部缺口已修复，v0.3.1按patch发布并完成生产实际范围回验；原计划已归档，见上述证据。媒体关联的后续调查、通用边界与外部案例验收统一从[固定流程](maintainers/media-linking.md)进入；工具/文档维护不改变现用版本。

## 接下来从哪里选

产品工作从用户本轮明确目标或 [GitHub Issues](https://github.com/ogas1024/anitrace/issues)／[看板](https://github.com/users/ogas1024/projects/1)选择，不继续扫描旧 P/H/T 阶段。已有新使用反馈；手机入口与 Projects 接入任务也仍 open。从旧文档提取但尚未提交的候选见接入清单；没有自动启动这些工作。
