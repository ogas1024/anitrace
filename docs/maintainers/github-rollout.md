# 本次维护系统的远端接入清单

核对日期：2026-10-29。保留接入结果、待验证行为和原阶段候选；完成接入核对并处理候选去向后归档。长期规则见 [GitHub 工作流](github.md)。

## 已完成与当前事实

- [PR #7](https://github.com/ogas1024/anitrace/pull/7) 已通过 CI 并合入 main，合并提交 `a09381a`；对应 main CI 也通过。反馈表单不再预设阶段标签，原 `Collect feedback` 工作流已退出。
- 用户自行通过 `gh auth refresh -s project` 补齐权限，复用 [Project 1](https://github.com/users/ogas1024/projects/1)，当前名称 `ProjectsKanban`，保持私有。AniTrace Board 视图只筛选该仓库 Issue，四种 Status 已建立，仓库已关联。
- 当前 [#1 手机入口](https://github.com/ogas1024/anitrace/issues/1) 在 Inbox，等待选择手机客户端；[#6 Projects](https://github.com/ogas1024/anitrace/issues/6) 在 Ready，未开始其剩余完整验收。此前两条 Issue 上的重复 `stage:inbox` 已移除，仓库旧标签定义与 closed Issue 历史保留。
- 2026-10-29 PR #24／#25 收尾时回读有 16 张 AniTrace Issue 卡片：Inbox 1、Ready 9、Doing 1、Done 5。此前补齐的 Ready／Doing 共 10 项；其中 #17 审核结论已保存并独立关闭，#19／#22 随 [PR #24](https://github.com/ogas1024/anitrace/pull/24) 合入 main 关闭。当时 #9 保持 open／Doing，待真实样本验收；其余可选择任务在 Ready。#9 后续已完成[真实样本验收与兼容修复](../reviews/emby-linking-2026-10-29.md#9-真实样本验收与兼容修复)，随本批合并关闭，并按流程回读 Done；当前远端状态以看板为准。另有一项保持原状，未纳入本次 Issue 状态调整。
- 状态补齐时回读整个 Project，确认仅 10 个目标 Status 变化，其他卡片、成员关系和 Issue 开关未变；源码交付后再次回读 #17／#19／#22 为 CLOSED 且 Status 为 Done，未手工补 Done，因此已有本次真实关闭→Done 的原生流转证据。变更前后快照保存在本地临时目录。
- 此前只读查询确认 auto-add、Item added、Item closed 开启；auto-close、关联 PR、合并 PR、自动加入子 Issue 规则关闭。本次未修改自动化配置；关闭流转已通过实际交付验证，但自动化的具体参数仍须在界面核对，不从结果推断全部配置。

## 剩余核对

1. 下次使用看板时核对 Board 的 Column field 为 Status，auto-add 选择 AniTrace 与 `is:issue is:open`，Item added 目标 Inbox、Item closed 目标 Done。公开 API 只读结果能确认启用状态，不能证明这些规则的具体参数。
2. 真实任务关闭→Done 已通过 #17／#19／#22 的本次交付回读验证；不要为测试关闭未完成反馈。#6 仍 open／Ready，具体自动化参数和多项目范围未全部核对，不提前结束。
3. 原阶段候选尚未全部整理为 Issue，保留如下。新反馈以远端 Issue 为准，不从旧文档自动创建任务。

看板列名无需调整，普通开发 Issue 的结束条件按现行工作流处理。`configure_github.py` 不创建 Project、不迁移 Issue、不删除旧标签；维护配置文件与远端实际配置分别核对。

## 原阶段文档里的候选去向

以下尚未创建 Issue，保留原意供用户下次选择；不承诺立即实现。不把已完成 P/H/T 任务批量导成几十大 Issue。

| 旧记录 | 建议去向 | 保留边界 |
|---|---|---|
| T11a：蜜柑／Nyaa 自动取标题 | 候选 enhancement Issue | 手工 URL／标题仍可用；只按站点读取单页 |
| 五态中在看→看过／看过→在看快捷入口 | 候选体验 Issue | 用户此前选择先保持现状，不继续自动微调 UI |
| 复杂资源整理与维护 Skill | 暂缓想法 | 等用户选择样本：跨季集号偏移、OVA/OAD、S00 与独立条目冲突；S00 只收想要的重要内容，不按 TMDB 全清单逼齐；不操作 115 或编写新平台 |
| 真实 Bangumi 写入验收 | 使用风险／验收任务 | 先指定对象、目标状态与恢复范围，不自动改收藏 |
| Emby 对象链接、真实通知／自动记录 | 按真实需要拆为候选任务 | 配置／真实事件另验，不能让可选媒体联动阻塞主产品 |
| 异机定时备份结果核对 | Homelab 运维任务 | 原机备份与恢复已有证据；先核对对应仓库和授权，不创建持续监控 |

原始详细文字保留在 [MVP 任务档案](../archive/mvp-tasks.md)。获准整理为 Issue 后，在本表填真实链接，再归档本清单；不保留长期双写。
