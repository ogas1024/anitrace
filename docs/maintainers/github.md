# GitHub 工作流

GitHub 是需求、代码交付和发布记录的协作中心。用户日常只需反馈与选择目标；Agent 负责整理、实现与可复查的交付。操作授权见 [Git 工作流](git.md)，上线见 [发布流程](releases.md)。

## 信息各放一处

| GitHub 功能 | 用法 | 不承担什么 |
|---|---|---|
| Issues | 原始反馈、期望、验收和最终结果 | 不能从标签推断开发授权 |
| Projects | 四列看板，Status 是唯一任务进度来源 | 不复制 Issue 正文，不与阶段标签双写 |
| PR | 一个目标的实现、检查、自审、数据影响和关联 Issue | 合并不证明生产已更新 |
| Actions | 确定性检查与手动候选发布 | 不调用付费 AI，不接触生产服务 |
| Dependabot | 每周分组提出依赖更新 | 不自动合并或部署 |
| GHCR / Releases | 私有镜像、版本说明、commit／digest manifest | 不等于线上版本 |
| Milestones | 确实需要的一组发布目标 | 不给日常杂事设虚假截止日期 |
| Security alerts | 可用的依赖风险入口，按实际适用性处理 | 不把“已启用”写成漏洞扫描通过 |

不另开 Wiki／Discussions 保存同一信息，Pages 不承载私人后端。GitHub 搜索和保存视图优先于另搭维护平台。单人不强制 CODEOWNERS 审批、Sprint、故事点或每轮 ADR。

## 反馈与任务

手机用“随手记下”表单或空白 Issue；一段原话足够，不要求用户诊断根因。Agent 整理时保留原话，补充可核实观察／期望／假设／信息缺口；重复项引用原 Issue 后再按授权关闭，不抹去来源。

新反馈由 Project 原生 auto-add 进入 Inbox；本地配置移除原自动阶段标签工作流，实际启用状态见 [接入清单](github-rollout.md)。看板不运行反馈内容、不分配 Agent、不触发编码。通过聊天提交反馈要有明确提交指令与可用写工具；成功返回链接，失败保留草稿。手机工具能访问什么必须实测，桌面插件成功不证明手机链路已通。

按用户选定的目标开始，临近执行才补验收与技术调查。短任务不用先写全套设计；大重构使用 [计划模板](templates/work-plan.md)，需要长期解释的取舍使用 [ADR](../decisions/README.md)。

## 四列看板

Project 的 **Status** 是唯一任务进度来源：`Inbox → Ready → Doing → Done`。四列分别回答“收到了什么、哪些已想清楚、现在在做什么、哪些结束了”，不再用 `stage:*` 标签复制。

| 状态 | 什么时候进入 | 什么时候离开 |
|---|---|---|
| Inbox | 新问题或想法，信息不全也先收下 | 整理出问题／期望与大致验收后进入 Ready；重复或不采纳则说明原因关闭 |
| Ready | 可以选择的候选工作，不表示已授权实施 | 用户明确选中并开始执行时进入 Doing；长期未选也不必设截止日期 |
| Doing | 正在调查、实现、验证、等待 PR 或上线 | 达到约定的交付终点后关闭 Issue，进入 Done |
| Done | 已交付，或明确不采纳／重复而结束 | 新问题另开 Issue；原问题被重开时按现状回到 Ready 或 Doing |

PR 的 Draft／检查／审阅状态表达代码进展，不再新增 Review 列。应用改动合并但未上线时仍为 Doing，在 Issue 留合并链接与“待部署”；不增加 Await release 列。阻塞写一句原因，暂缓的候选留 Ready，不继续扩展标签或状态。

默认一次推进一个主要目标。状态整理由 Agent 在已授权的维护范围内完成；拖到 Doing 本身不是执行授权。`kind:*` 仅按需分类，帮助搜索和版本说明。

应用问题默认 `Refs #N`，实际上线核对后关闭。纯仓库任务合并并通过相应检查即可结束；只需合并就满足验收时可用 `Closes #N`，若还要观察 main 上的新工作流则继续 `Refs`，运行通过后再关。Done 统一表示该任务已经结束，具体是代码合入还是线上生效，在任务验收里说明。

## Projects 的具体方案

优先复用个人维护 Project；若没有合适的再建一个，AniTrace 用仓库过滤视图。看板集中放 **Issue 卡片**，关联 PR 留在 Issue 的 Development 区或正文，不把同一工作拆成 Issue 和 PR 两张卡。小修复仍可直接 PR，无需为凑看板新增 Issue。

只需要一个按 Status 分组的 Board。默认显示标题、分类标签及关联 PR；确有一批发布目标才用 Milestone。无需故事点、必填优先级或每日拖卡仪式。

原生自动化设置：

1. Auto-add 选择 `ogas1024/AniTrace`，过滤 `is:issue is:open`；新项默认 Inbox。启用不会回填历史项，要手动补入现有 open Issue。
2. Issue 关闭 → Done。不要启用“拖到 Done 就关闭 Issue”或“PR 合并就视为交付完成”的规则，避免提前结束待上线工作。
3. Ready／Doing 在实际整理和开始时更新；重开 Issue 时核对 Status，不能留在 Done。不为这几次转换引入自定义同步脚本或高权限 PAT。

当前 Projects 查询缺 `read:project`，看板尚未建立／核对，见 [#6](https://github.com/ogas1024/AniTrace/issues/6)。补齐正常账号权限并获远端配置授权后，按 [接入清单](github-rollout.md) 实施和验证。此前继续从 Issue／PR 获取信息，**不建立替代的阶段标签系统，也不声称四列看板已启用**。

能力依据：[原生工作流](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/using-the-built-in-automations)、[自动加入与历史项限制](https://docs.github.com/en/issues/planning-and-tracking-with-projects/automating-your-project/adding-items-automatically)。四个状态及其交付定义是本项目的取舍。

## CI、依赖与权限

[CI](../../.github/workflows/ci.yml) 在 PR、main push、手动运行触发；[共享检查](../../.github/workflows/checks.yml) 运行测试、构建、文档／脚本／发布输入、ShellCheck 与 actionlint。根据整个 diff 选择前后端，未知或共享契约变更做完整检查；同分支过时运行取消。

Actions 固定完整 SHA，token 最小权限，checkout 不持久化凭据；不使用 `pull_request_target` 执行提交代码。没有生产 secrets、生产 self-hosted runner 或自动部署。CI 不能代替 UI 实际渲染和动效检查。

Dependabot 保持每周分组和少量 open PR；先看 breaking changes、安全适用性、锁文件及行为回归，再按授权合并。运行时升级同步 mise、CI、Docker 与依赖约束。安全告警按风险处理，不批量忽略；没有执行 Python／镜像扫描就不声称做过。

main 当前 active ruleset 要求 PR 与实际 CI、禁止强推／删除，审批人数 0。套餐和权限随时可能变化；重新配置前核对真实状态，不自动购买套餐／公开仓库／扩大凭据。

配置预览：

```bash
uv run --project backend --frozen python scripts/configure_github.py --repository ogas1024/AniTrace
```

默认不联网、不写远端；明确授权配置后才使用 `--apply`。修改必需检查时先确认实际成功的 check 名称，避免误设导致无法合并。未授权时把具体差异放在 [接入清单](github-rollout.md)。

## 成本与维护

源码 CI 和发布不使用 AI 额度，但 runner／缓存／私有 Packages 有账户配额。双架构只在手动准备版本时运行，不开启持续后台任务或自动升级服务。日志与 artifacts 短期保留，Release manifest 长期保留；依赖机器人和自动标签不会开始开发。

依据：[GitHub flow](https://docs.github.com/en/get-started/using-github/github-flow)、[Projects 最佳实践](https://docs.github.com/en/issues/planning-and-tracking-with-projects/learning-about-projects/best-practices-for-projects)、[规则集可用性](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets)。这是适合当前个人项目的选择，不宣称存在唯一的 Vibe Coding 标准。
