# 文档地图

日常先看 [当前状态](STATUS.md) 和 [维护流程](../CONTRIBUTING.md)，再按任务阅读下表。无需每次通读所有文档；历史阶段不是自动执行队列。

## 找到当前规则

| 任务 | 文档 |
|---|---|
| 了解产品、收藏和页面 | [产品与交互](product/overview.md) |
| 观看记录、重看、补录 | [观看语义](product/watching-history.md) · [观看体验](product/watching-experience.md) |
| 架构、数据责任、可替换边界 | [架构与数据](reference/architecture.md) |
| Bangumi／Emby 外部协议 | [服务接入](reference/integrations.md) · [Emby 观看联动](reference/emby-watching.md) |
| API 与错误语义 | [API 参考](reference/api.md) · [Agent REST](guides/agent-api.md) |
| 来源标题与人工标签 | [资源契约](reference/resource-tags.md) |
| 页面、控件、图标、动效 | [UI 参考](reference/ui.md) |
| 验收行为与导出 | [行为用例](reference/acceptance.md) · [export v2 Schema](contracts/export-v2.schema.json) · [示例](contracts/export-v2.example.json) |
| 本地开发与运行 | [代码入口和检查命令](guides/development.md) · [本地运行与数据工具](guides/local-development.md) |
| 运维、Docker、Emby 配置 | [运维与恢复](guides/operations.md) · [容器手册](guides/containers.md) · [Emby 使用](guides/emby.md) |
| 整体重做与资料转换 | [重构指南](guides/refactoring.md) |

## 维护项目

| 任务 | 文档 |
|---|---|
| Emby自动关联调查、通用边界与案例验收 | [媒体关联排查流程](maintainers/media-linking.md) |
| Agent 如何完成一个目标 | [开发规范](maintainers/development.md) |
| 分支、签名提交、PR 和撤回 | [Git 工作流](maintainers/git.md) |
| 反馈、Projects、CI、依赖维护 | [GitHub 工作流](maintainers/github.md) |
| 记完 Issue 后具体怎么操作 | [操作示例](../CONTRIBUTING.md#已经记录了-issue接下来怎么操作) |
| Agent 如何整理反馈 | [整理与编排](maintainers/github.md#从原话到可实施的-issue) · [Issue 整理模板](maintainers/templates/issue.md) |
| 本次还需要哪些远端操作 | [GitHub 接入清单](maintainers/github-rollout.md) |
| 检查范围与证据 | [验证规范](maintainers/verification.md) |
| 版本、镜像、上线和恢复 | [发布流程](maintainers/releases.md) |
| 文档放哪里、如何防止过时 | [文档维护规则](maintainers/documentation.md) |
| 跨会话大任务 | [计划模板](maintainers/templates/work-plan.md) · [执行中的计划](plans/README.md) |
| 长期设计取舍 | [ADR 索引](decisions/README.md) · [ADR 模板](maintainers/templates/decision.md) · [0001 维护工作流](decisions/0001-personal-maintenance.md) |

## 现状、证据和历史

[STATUS](STATUS.md) 保存当前能力与限制；[reviews](reviews/README.md) 保存绑定日期／版本的验收；[archive](archive/README.md) 保存已退出执行入口的旧计划与状态。[旧路径映射](archive/path-map.json) 可查原编号文档。

用户最新明确要求优先；product/reference 约束本轮行为，代码和实际运行决定已实现事实，历史证据只证明当时执行过的范围。发生冲突时修正对应现行规则，不让读者在多份旧“补充”里挑答案。生成 OpenAPI 和 export Schema 是机器接口来源，文档不复制一份完整 OpenAPI。
