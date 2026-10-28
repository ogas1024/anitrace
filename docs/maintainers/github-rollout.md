# 本次维护系统的远端接入清单

日期：2026-10-28。用于把已准备的本地改动落实到 GitHub；完成后将本清单移入 archive 并更新入口。不是第二份长期 backlog，也不是自动执行授权。

## 已核对

- 本地起点 `b43c064`，开始时工作树干净；当前任务分支 `docs/maintenance-workflow`（按用户偏好重命名，未改远端分支）。
- 连接的 GitHub 插件确认私有仓库、main 默认分支，允许 merge／squash，禁用 rebase／auto-merge。
- `gh api` 只读确认 `main-maintenance`（26025247）active，必需 `checks / Source checks`、严格主线最新、审批 0、禁止强推／删除；合并后删已合并远端分支已启用。v0.1.0 仍为 draft，target 为 e3974a7。
- `gh project list` 返回缺少 `read:project`。本轮未刷新认证、扩大权限或创建看板。
- 两条 open Issue 为 [#1 手机入口](https://github.com/ogas1024/AniTrace/issues/1) 和 [#6 Projects](https://github.com/ogas1024/AniTrace/issues/6)，保留原文与范围。

## 本地已准备、远端待执行

1. 推送 `docs/maintenance-workflow`，创建“重建长期维护文档与工作流”PR；只触发现有源码 CI，不构建镜像或部署。CI／自审通过后按合并授权进入 main，本地随后快进同步。
2. 合并后反馈表单不再预设阶段标签，原 `Collect feedback` 工作流退出；保留一段原话的表单和空白 Issue。核对 GitHub 实际展示和 main 检查；本地文件变化不等于远端已生效。
3. 用户通过正常账号授权补齐 Projects 所需权限后，读取并复用合适的个人 Project，配置 **Inbox／Ready／Doing／Done**。仅新增必要的 Status 选项与一个按 Status 分组的 Board；不要覆盖其他项目的已有字段或视图。auto-add 选择 AniTrace 和 `is:issue is:open`，默认 Inbox；Issue 关闭自动 Done，关闭反向“Done 关闭 Issue”和不合适的“PR 合并即完成”规则。
4. 补入现有 open Issue，核对原文和实际进展后设置 Status。迁移旧 `stage:inbox`→Inbox、`stage:ready`→Ready、`stage:doing`／review／await-release→Doing；待上线原因保留在正文。暂缓项按是否已整理放 Inbox 或 Ready，不推断为授权开工。映射只是初值，不能不看当前事实机械套用。
5. 确认卡片与 Status 正确后，再移除这些 open Issue 上重复的阶段标签；仓库级旧标签和 closed Issue 历史保留，不主动删除。当前配置仅维护分类标签；`configure_github.py` 不创建 Project、不迁移 Issue，也不会删除旧标签。只有授权整套设置应用时才使用 `--apply`。
6. 用现有 Issue 核对已加入、显示状态和关联链接；关闭→Done 的实际验证等待一项真正完成且获准关闭的任务，不能为测试关闭未完成反馈。保存 Project 链接、检查结果和未验范围，再归档本清单。

步骤 1–2 可先按明确授权完成；步骤 3–6 还需要可用的 Projects 权限和远端配置授权。权限不足时如实停在该步骤，保留原 Issue 信息，不用新的标签状态机替代，也不自动扩大凭据权限或购买套餐。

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
