# 本次维护系统的远端接入清单

核对日期：2026-10-29。保留接入结果、待验证行为和原阶段候选；完成接入核对并处理候选去向后归档。长期规则见 [GitHub 工作流](github.md)。

## 已完成与当前事实

- [PR #7](https://github.com/ogas1024/AniTrace/pull/7) 已通过 CI 并合入 main，合并提交 `a09381a`；对应 main CI 也通过。反馈表单不再预设阶段标签，原 `Collect feedback` 工作流已退出。
- 用户自行通过 `gh auth refresh -s project` 补齐权限，复用 [Project 1](https://github.com/users/ogas1024/projects/1)，当前名称 `ProjectsKanban`，保持私有。AniTrace Board 视图只筛选该仓库 Issue，四种 Status 已建立，仓库已关联。
- 原有 [#1 手机入口](https://github.com/ogas1024/AniTrace/issues/1) 在 Ready、[#6 Projects](https://github.com/ogas1024/AniTrace/issues/6) 在 Doing，原文保留；这两条 Issue 上的重复 `stage:inbox` 已移除。仓库旧标签定义与 closed Issue 历史未删除。
- 2026-10-29 只读查询确认 Project 有 12 张卡片；新增 #9–#18 在 Inbox。auto-add、Item added、Item closed 开启；auto-close、关联 PR、合并 PR、自动加入子 Issue 规则关闭。新增反馈已出现在看板，但本次未观察每张卡片的加入事件，不能据此声称逐项自动化验收完成。
- 用户选择自行操作网页，本轮只读查询远端；不重新登录浏览器、不改看板配置、不自动开始新反馈的开发。

## 剩余核对

1. 下次使用看板时核对 Board 的 Column field 为 Status，auto-add 选择 AniTrace 与 `is:issue is:open`，Item added 目标 Inbox、Item closed 目标 Done。公开 API 只读结果能确认启用状态，不能证明这些规则的具体参数。
2. 下一项真正完成且获准关闭的任务，观察 Issue 关闭是否同步到 Done；不为测试关闭未完成反馈。#6 仍 open，本轮不提前结束。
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
