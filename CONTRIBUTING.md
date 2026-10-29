# 维护 AniTrace

这是一个持续使用、持续改造的个人项目。用户只需说明哪里不顺手或希望怎样；Agent 负责把自然语言变成可验证的变化。无需先写技术方案，也不用把每个小修复升级成完整项目。

## 一次日常修改

可以先记录、隔一段时间批量整理，再根据 AI 订阅额度选择实施。整理包括提炼、合并／拆分与编排建议，是独立工作，不要求当场开发。具体做法见 [从原话到可实施的 Issue](docs/maintainers/github.md#从原话到可实施的-issue)。

1. **收下反馈**：一句原话即可保存到 [Issue](https://github.com/ogas1024/AniTrace/issues/new/choose)。保留原意，观察与猜测分开；记录不自动开发。
2. **整理与选择**：Agent 按需把反馈整理成目标、建议验收、范围／依赖和工作大小，用户再决定这次做哪项或哪一组。开工时核对当前版本与代码；小修复可直接做，无需先开 Issue 或等计划审批。推荐顺序和 Ready 都不构成开工授权。
3. **实现闭环**：开一个描述工作主题的短期分支；必要的 UI、API、持久化、测试与契约一起完成。复杂重构才写[工作计划](docs/maintainers/templates/work-plan.md)。
4. **验证与自审**：按[风险选择检查](docs/maintainers/verification.md)，看实际输出和 UI。通过后签名提交；说明证据、数据影响和限制。
5. **交付到 GitHub**：准备 PR，已有授权内推送／创建／更新；否则一次说明分支、范围和验证，请用户确认剩余远端动作。CI 通过并自审后按授权合并，保持 main 可用。
6. **按需上线**：普通开发 Issue 在实现和检查完成、PR 合入 main 后关闭；待发布变化由 PR 与当前部署版本之间的差异追踪，按需要批量发布。任务明确要求生产生效或真实联调时，完成该验收后才关闭。合并、发布和部署分别记录。

例如“详情页的集数不好点，帮我改”已授权本地实现和验证；“帮我记录一下”只收集；“把这次改动推上去并开 PR”涵盖该分支的推送与 PR，不自动涵盖合并或部署。不要求用户重复已给出的授权。

## 常用入口

| 场景 | 使用的文档 |
|---|---|
| 先看现在的事实 | [STATUS](docs/STATUS.md) |
| 找命令与代码入口 | [开发指南](docs/guides/development.md) |
| 控制实现质量和 Agent 上下文 | [开发规范](docs/maintainers/development.md) |
| 提交、PR、同步、撤回 | [Git 工作流](docs/maintainers/git.md) |
| Issue、Projects、Actions、依赖维护 | [GitHub 工作流](docs/maintainers/github.md) |
| 判断做什么检查、怎么证明 | [验证规范](docs/maintainers/verification.md) |
| 镜像、版本、上线与恢复 | [发布流程](docs/maintainers/releases.md) |
| 完全重构 | [重构指南](docs/guides/refactoring.md) |
| 新增／更新文档 | [文档维护规则](docs/maintainers/documentation.md) |

## 维护节奏

一次只推进一个主要目标；临时修复可用独立 worktree。空闲时批量整理 Inbox 中的反馈，优先实际影响使用的问题；没有截止日期就不造 Sprint。定期在使用反馈中检查未发布变更、依赖 PR 和恢复能力；这是人工选择的节奏，不启用后台 Agent 或定时任务。

Project 帮助挑选反馈和查看在做的工作，状态可以跳过；Ready 只用于确实值得提前整理的候选。小修复可直接 PR，不为填看板补 Issue。Issue 关闭触发 Done，PR 表达代码审查，部署记录说明线上实际版本；标签只分类。文档随行为变更，不为每轮聊天添加“总结文档”。重大且难以逆转的决定才写 [ADR](docs/decisions/README.md)，普通取舍留在 PR。
