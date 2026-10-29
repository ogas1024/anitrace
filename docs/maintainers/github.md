# GitHub 工作流

GitHub 是需求、代码交付和发布记录的协作中心。用户日常只需反馈与选择目标；Agent 负责整理、实现与可复查的交付。操作授权见 [Git 工作流](git.md)，上线见 [发布流程](releases.md)。

## 信息各放一处

| GitHub 功能 | 用法 | 不承担什么 |
|---|---|---|
| Issues | 原始反馈、期望、验收和最终结果 | 不能从标签推断开发授权 |
| Projects | 挑选候选、查看当前工作，Status 表达工作安排 | 不复制 Issue 正文，不代替 PR 或部署状态 |
| PR | 一个目标的实现、检查、自审、数据影响和关联 Issue | 合并不证明生产已更新 |
| Actions | 确定性检查与手动候选发布 | 不调用付费 AI，不接触生产服务 |
| Dependabot | 每周分组提出依赖更新 | 不自动合并或部署 |
| GHCR / Releases | 私有镜像、版本说明、commit／digest manifest | 不等于线上版本 |
| Milestones | 确实需要的一组发布目标 | 不给日常杂事设虚假截止日期 |
| Security alerts | 可用的依赖风险入口，按实际适用性处理 | 不把“已启用”写成漏洞扫描通过 |

不另开 Wiki／Discussions 保存同一信息，Pages 不承载私人后端。GitHub 搜索和保存视图优先于另搭维护平台。单人不强制 CODEOWNERS 审批、Sprint、故事点或每轮 ADR。

## 反馈与任务

手机用“随手记下”表单或空白 Issue；一段原话足够，不要求用户诊断根因。Agent 整理时保留原话，补充可核实观察／期望／假设／信息缺口；重复项引用原 Issue 后再按授权关闭，不抹去来源。

新反馈由 Project 原生 auto-add 进入 Inbox，实际启用状态见 [接入清单](github-rollout.md)。原自动阶段标签工作流已随 PR #7 退出。看板不运行反馈内容、不分配 Agent、不触发编码。通过聊天提交反馈要有明确提交指令与可用写工具；成功返回链接，失败保留草稿。手机工具能访问什么必须实测，桌面插件成功不证明手机链路已通。

整理和实施可以分开进行：先把随手反馈变成可供选择的任务，用户再按意愿和可用 AI 额度安排实施。临近执行才做深入技术调查；短任务不用先写全套设计。大重构使用 [计划模板](templates/work-plan.md)，需要长期解释的取舍使用 [ADR](../decisions/README.md)。

## 从原话到可实施的 Issue

用户操作入口见 [已经记录了 Issue，接下来怎么操作](../../CONTRIBUTING.md#已经记录了-issue接下来怎么操作)，包含可直接使用的整理、同步、实施和交付示例。以下规则用于 Agent 执行，不要求用户逐条操作。

日常分为三种操作，使用自然语言即可，不要求固定命令：

| 用户意图 | Agent 产出 | 停在哪里 |
|---|---|---|
| “记一下……” | 原话、附件和最低限度标题；明确提交指令下写入 Issue | 保存并返回链接，不展开技术调查 |
| “整理 Inbox，不实施” | 提炼目标与建议验收，去重／拆分建议、依赖和候选顺序 | 给出整理结果；没有远端写授权则保留草稿，不启动实现 |
| “这次做 #N，先做到……” | 核对任务仍适用，完成该范围的实现、检查和交付 | 本轮授权范围内的完成条件；不自动接着做队列下一项 |

“整理并同步到 GitHub”授权本次范围内的标题／正文更新、新建拆分项、关系和看板整理；不授权实现。关闭重复项／不采纳项须在整理范围中明确包含，保留来源和原因；不删除原 Issue。已有明确授权不逐条重复确认。

用户选定功能或 Issue 即默认授权 Agent 完成实现与源码交付：Doing、验证、签名提交、推送、PR、CI／审查修复、合并、结果回填、关闭满足验收的 Issue 和 Done 回读。无需在 GitHub 流程中逐步询问。用户明确要求“只做本地”“暂不合并”“不改任何远端”时按该次限制执行；功能选择与只记录／整理的意图仍分开。

整理时按以下顺序处理：

1. **先理解反馈。** 读完整正文、相关讨论和可访问附件，保留原话与来源链接；附件无法查看就标明。把观察、用户期望、Agent 建议和待核实假设分开，不按短标题缩减需求，不编造复现步骤或原因。
2. **按结果归并。** 同一问题的不同现场收敛到一个主 Issue，并引用各来源；仅主题相近不合并。一个反馈包含可独立交付的目标时拆分；一个目标的前端／后端／测试通常仍属于同一任务。父子 Issue 仅在确有多次交付时使用。
3. **形成可选任务。** 按 [Issue 整理模板](templates/issue.md) 写清问题、希望的结果和少量可观察的验收。只保留有用栏目。未确认的产品选择写成待确认或建议，不能伪装为用户原话；只有影响范围／验收的缺口才集中询问，非关键未知留给实施调查。
4. **给出编排建议。** 区分真正的前置依赖与只是建议一起做的相关项；确认依赖才使用 GitHub blocked-by，相关项用链接。简要标注预计工作大小（小／中／大或未知）、主要风险与依据，不估算精确 token／订阅消耗。优先给出少量可选组合，例如低风险小修、一个完整功能或一段大重构。
5. **同步 Ready，再等待选择。** 已能说明目标、验收与范围的候选放 Ready 并回读确认；只有目标本身尚不明确、需要用户先决定的才留 Inbox 并标明缺口。调查型任务也可以 Ready；实现方案、预计耗时或技术细节未确定不阻止进入候选。候选排序是建议，不是排期承诺；不因为有额度、移动卡片或写了“下一步”就启动实施。

整理默认只读取 Issue 和相关文档，必要时做少量只读代码定位。需要运行环境、深入复现或验证架构时，作为调查候选交给用户选择，不在整理过程中悄悄花掉实施预算。所有 AI 整理也会消耗当前会话额度；频率与范围由用户触发，不建立后台 AI 工作流。

每批整理的交付用一张简表：`来源 Issue → 保留／合并／拆分 → 目标与建议验收 → 大小／风险 → 依赖与建议顺序`，最后列出真正需要用户决定的问题。完整正文留在各 Issue；不另建长期双写的任务总表。用户按订阅额度选择一项或一个明确组合后，再进入开发闭环；隔一段时间开工时重新核对代码、部署差异和需求是否变化。

GitHub 原生 [子 Issue](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/adding-sub-issues) 和 [依赖关系](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-issue-dependencies) 足以表达必要结构；无需额外机器人、调度器或额度字段。

## 看板服务于选择和执行

先按需要选择任务，再让看板反映事实。当前沿用 Inbox／Ready／Doing／Done，列数和名称是可调整的展示方式，不是必须走完的阶段。GitHub 没有规定个人项目必须使用四列。

| 状态 | 用法 |
|---|---|
| Inbox | 新反馈，或目标仍缺少关键选择的想法；说明缺口，不要求先补齐技术方案 |
| Ready | 已整理到可供用户选择的任务，包括调查；未选定实施，技术方案可以在开工后确定 |
| Doing | 已授权且正在推进的任务，包括实现、验证与 PR；默认只推进一个主要目标 |
| Done | 任务已结束；由 Issue 关闭同步，具体结果看 Issue 的关闭原因与关联 PR |

明确的小修复可从 Inbox 直接进入 Doing，大任务的一次交付也无需另建一套阶段。未选候选不必全部整理；已经整理好并同步的候选应进入 Ready。临时小改动可直接 PR，不为填看板新建重复 Issue。

PR 的 Draft、检查和审阅状态已经表达代码进展，先使用这些原生信息；阻塞在 Issue 写原因。标签只按需分类，不再用 `stage:*` 复制看板。拖到 Doing 本身不构成开发或部署授权。

### 状态同步是执行步骤

1. **整理交付前**：同步本次范围内的 Issue 后，逐项判断是否已可选择；可选择的写入 Ready，保留应继续 Doing／Done 的已有项。目标未明确的留 Inbox，并向用户说明缺少的选择。仅要求本地草案时不写远端。
2. **实施前**：从用户本轮授权列出选定 Issue／组合，核对看板当前字段和实际状态，将本次开始执行的项写入 Doing，再进入实现。相关但未选定的 Issue 保持原状；不等到创建 PR 才表达开工。
3. **每次写后回读**：确认 Issue 确在目标 Project、Status 的真实值正确。接口返回成功不替代读回；已有目标值时跳过写入。缺卡片时在本次状态同步授权内补入，按当前工作阶段设置状态。
4. **本地检查通过后判断交付批次**：按 [风险与批次](git.md#按风险选择交付批次)决定独立交付或与同主题小改攒批；形成批次后按下节连续推进到结束。待批、待 PR／合并或要求的真实验收时仍留 Doing；攒批须明确提交、检查、原因与时机，不能默默搁置。用户限制范围或存在实际阻碍时，报告具体剩余项。
5. **同步受阻时**：保留本地进展，明确报告未同步的 Issue、实际状态、目标状态与原因；工具权限允许范围内使用既有 GitHub 连接或 `gh`，不隐藏失败、不自行扩大凭据权限。用户限制远端写入时不绕过。

一次明确选择可以覆盖同一交付目标的多个 Issue，它们可同时 Doing。这里只同步事实，不启动额外工作，不为拖卡建立后台 Agent 或自定义同步服务。结束条件仍按下节处理。

## Issue 的完成与上线

开工时以所选任务的验收确定结束条件，Doing 是中间状态。源码流程按合理交付批次执行，可让多个同主题小提交共用一条 PR／CI，不要求每个 Issue 单独跑完整流程。不同交付类型分别结束，不因同批实现而互相拖住：

| 任务类型 | Doing 之后的闭环 |
|---|---|
| 开发／修复 | 验证与自审 → 签名提交 → 推送并创建关联 PR → 当前提交的必需 CI 通过 → 按授权合并 main → Issue 关闭 → 回读 Done → 本地 main 快进到远端结果 |
| 调查／审核 | 完成约定调查 → 交付有证据和限制的结论 → 按授权将结论保存到 Issue 或共享文档 → 满足其验收后关闭 → 回读 Done；独立调查不必等待无关功能上线 |
| 明确要求真实联调／生产生效 | 源码交付后继续完成要求的真实验收 → 保存结果 → 按授权关闭 → 回读 Done；只完成本地合成验证时保留未完成项 |

普通开发 PR 通过相关验证和自审，且解决 Issue 的验收时使用 `Closes #N`；GitHub 在合入默认分支后自动关闭 Issue。部分实现、大重构中的一步，或还需真实环境验收的任务使用 `Refs #N`。不能为了清空 Doing 而删掉未满足的验收；需要拆出后续任务时明确剩余目标与关联，并取得范围变更授权。

用户负责选定要做的功能，常规源码交付由 Agent 自动完成；遇到 CI 或审查问题先修复，不在每一步重复索要许可。只有用户明确限制该次范围时才停在指定阶段。发布／部署按选定的上线目标推进，真实服务写入依其具体范围执行；不能将源码合并声称为生产生效。

关闭后必须回读 Issue 的 closed 状态及 Project 的 Done；原生自动化未更新时，在交付授权内补齐 Status 并再次回读。若仍不同步，报告具体未闭环项与原因。交付结果列出实际结束的 Issue，以及仍 open 的项、剩余验收和下一步；不把所有相关 Issue 一起包装成完成。

Done 表示该任务结束，不承诺生产版本已更新。未上线变化从实际部署 commit 到目标 commit 的 PR 差异和 Release 追踪；需要集中发布时，按 [发布流程](releases.md) 用一个发布任务处理。只有任务目标明确是“上线并确认问题消失”“真实服务联调”时，才继续留在 Doing 等待这一验收。线上仍存在的问题必须如实说明，不能拿 Issue 关闭当作部署证据。

重复、不采纳等反馈写明原因后关闭，重开时核对实际进展并更新状态。不要为了测试自动化关闭未完成任务。

## Projects 的具体方案

优先复用个人维护 Project；若没有合适的再建一个，AniTrace 用仓库过滤视图。看板集中放 **Issue 卡片**，关联 PR 留在 Issue 的 Development 区或正文，不把同一工作拆成 Issue 和 PR 两张卡。小修复仍可直接 PR，无需为凑看板新增 Issue。

只需要一个按 Status 分组的 Board。默认显示标题、分类标签及关联 PR；确有一批发布目标才用 Milestone。无需故事点、必填优先级或每日拖卡仪式。

原生自动化设置：

1. Auto-add 选择 `ogas1024/AniTrace`，过滤 `is:issue is:open`；新项默认 Inbox。启用不会回填历史项，要手动补入现有 open Issue。
2. Issue 关闭 → Done；由解决该问题的 PR 使用 `Closes` 关闭普通开发任务。保留“拖到 Done 就关闭 Issue”为关闭，避免仅整理看板时改变任务结论。
3. Ready／Doing 由 Agent 按上述执行步骤及时更新；原生关联 PR → Doing 可以作为补充，但不能代替开工时更新。当前视图只展示 Issue，PR 合并 → PR 卡片 Done 对这个视图没有必要。重开 Issue 后核对 Status，不为这些转换引入自定义同步脚本或高权限 PAT。

已接入 [个人 Project](https://github.com/users/ogas1024/projects/1) 的 AniTrace 视图；实际配置与仍需核对的行为见 [接入清单](github-rollout.md)。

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
