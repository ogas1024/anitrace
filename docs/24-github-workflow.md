# GitHub：从随手反馈到可恢复更新

2026-10-28 建立。面向单人长期维护：私有仓库、私有 GHCR 镜像、少量短期分支；尽量减少记录和发布的手工操作。实际启用／运行证据以 [STATUS](STATUS.md) 与 [本轮验收](reviews/github-maintenance-2026-10-28.md) 为准。

## 1. 各自保存什么

| 位置 | 保存的内容 |
|---|---|
| GitHub Issues | 原始反馈、讨论、验收目标、执行／上线结果 |
| GitHub Projects（可选的汇总视图） | 跨项目排期；不再复制一份任务正文 |
| PR 与源码提交 | 一个可验证闭环的实现、检查、自审与反馈引用 |
| Actions | 确定性检查、可复查日志、镜像构建；不调用付费 AI |
| GHCR | amd64／arm64 镜像、OCI 来源／版本／提交标签、构建 provenance 与 SBOM |
| GitHub Releases | 版本说明、数据变化和绑定 commit／镜像摘要的 manifest |
| 仓库文档 | 已采纳的需求／契约、当前实现、操作方法；未采纳灵感只留 Issue |
| 运行服务器与既有备份系统 | 正式数据库、秘密、部署配置和实际恢复证据 |

GitHub 保存代码与发布产物；AniTrace 仍在现有 NAS／VPS 运行。Pages 不承载这个需要后端与私人数据的应用。不建立第二套 Wiki、Discussions 或自托管看板来重复保存同一份记录。

## 2. 手机记录与 Agent 整理

使用仓库 Issues 的“随手记下”模板或空白 Issue，必填仅一段原话。设备、时间、截图、版本不知道就留空。聊天助手可代写／提交，但必须确实拥有目标仓库的 Issue 写工具；仅连接代码读取工具不代表可以提交。提交成功返回链接，失败明确标为草稿，不能说已保存到 GitHub。

所有新 Issue 由 **Collect feedback** 加 `stage:inbox`。它只加标签，不检出源码、不执行反馈文字、不分配 Agent、不触发开发，不消耗 AI 额度。记录助手适合只授予 Contents read 与 Issues write；不给源码写入、服务器或生产凭据。

整理时保留原话，区别观察、期望、假设与核实结论。可标注 kind、重复反馈和信息缺口，新增说明不要抹去用户原意；不擅自将推测写成技术根因。手机端只能读取可访问的远端版本，本地未推送改动与实际线上镜像要另行核对。

建议把这段作为记录助手的固定约定：

> 我在维护自己的软件。收到反馈先保存原话，只做轻整理；信息不全先收下。明确要求提交时创建目标仓库的 Inbox Issue 并返回链接。记录／整理不授权开发、改代码、运行服务或部署。需要调查时再读取必要的项目资料；技术根因未经验证标记为假设。

一次有时间／额度时，再批量整理新反馈。整理不要求生成全部技术方案。用户选择一个 Issue 时才进入实现；普通小修复可直接明确范围，不强制先补一张卡。

## 3. 状态和排期

`stage:inbox` → `stage:ready` → `stage:doing` → `stage:await-release` → 上线核对后关闭。

- Inbox：原始反馈；ready：已整理的候选；标签和看板移动都不构成执行授权。
- doing：用户明确选择了工作；Agent 读当前代码与范围后做一个闭环。
- await-release：本地／CI 通过，等待实际发布／上线，不等于用户正在使用新版。
- 暂缓用 `deferred`；不采纳可说明理由关闭，不添加虚假截止日期。
- stage 标签应互斥，整理／执行 Agent 更新阶段时移除上一阶段。新 Issue 工作流只负责首次收集。

看板只作视图，正文留在 Issue。个人 Project 可汇总多个仓库；优先用 GitHub 内置 auto-add 配置 `repo:ogas1024/AniTrace is:issue is:open`，不可用时手动加入或使用 Issue 标签列表。不为看板自动化额外保存个人高权限 token，不把“脚本已写好”说成远端看板已启用。

## 4. 日常开发与远端边界

本地仍按 [17](17-git-workflow.md) 自动选择短期分支、精确暂存、签名提交与验证；remote push／PR／合并按当轮具体授权执行。GitHub 建仓的本轮授权不是今后所有任务自动发布的授权。

共享后的主线改动优先 PR：把检查结果、用户可见变化、数据影响集中在一处。单人不强制第二个人审批，不把必需自审冒充独立审查；支持一人自助完成维护。PR 默认 `Refs #编号`，不用 `Fixes` 让合并提前关闭尚未上线的反馈。

**CI** 在 main push、PR 和手动运行时检查锁定依赖、后端测试、前端测试／构建、文档／Schema、发布输入、ShellCheck 和 actionlint。只读 token，不接收生产 secrets，不用 `pull_request_target` 执行提交的代码。

源码检查按整个 push／PR 的 diff 选择：仅文档变化保留文档、脚本边界、发布元数据和工作流校验；后端／前端变化分别运行对应套件。共享契约／工作流／运行时变化、初次 push、无法确认差异及手动运行一律全量，不能只看最后一个提交而漏掉前面的改动。

GitHub Actions 全部使用核实的完整 commit SHA，Dependabot 每周提出分组更新；不自动合并、不自动发布。uv／pnpm／Docker 和 Actions 配置一并维护，运行时版本升级需要同步 mise、工作流、Docker 与锁文件。相关 UI 改动仍按本轮范围做真实浏览器验证，CI 不能凭编译证明视觉／动效。

私有仓库的 rulesets／分支保护／Environment 功能依套餐可用。能启用时保护 main、禁止 force push／删除并要求 CI；单人不要求其他人批准。不能启用时如实记录，不声称存在强制门禁，也不为此默认购买套餐或公开仓库。生产授权通过没有服务器权限的发布流程来隔离，不依赖套餐可能缺失的 required reviewers。

仓库设置与标签通过 [configure_github.py](../scripts/configure_github.py) 预览／应用：`uv run --project backend --frozen python scripts/configure_github.py --repository ogas1024/AniTrace` 默认只预览；在远端配置授权内加 `--apply`，已有标签只更新、不删除其他标签。CI 实际成功后可加 `--required-check '实际 check 名称'` 创建／更新 main 规则；套餐拒绝时退出码 2 并列出限制，不把部分应用报为全部成功。脚本不创建仓库、不推送、不刷新 token，不开启付费安全功能。

## 5. 版本准备和镜像发布

普通提交只运行源码 CI，不构建／发布双架构镜像。准备发布时：

1. Agent 更新应用版本：backend pyproject 与 uv.lock、frontend package.json、OpenAPI 和备份 manifest 的 application_version。按 [14](14-development-tasks.md) 与当前需求更新受影响验收，不冻结旧模型。
2. 新建 `.github/releases/vX.Y.Z.json` 与同名 Markdown。填写当前迁移 head、导出版本、`none/additive/breaking` 数据变化、迁移与恢复说明；JSON 无凭据、用户数据或服务器路径。
3. `scripts/release_metadata.py` 核对版本、Schema、迁移 head 和说明。它拒绝不合法版本和混合来源的镜像回执；不对运行数据库做迁移。
4. 在用户授权下将经过检查的候选送到 main，然后手动运行 **Prepare release**，选择 main 与版本号。它拒绝非 main 分支、已有 Git tag 和已有镜像版本，不自动推 `latest`。
5. 源码检查通过后，在 GitHub 的两种原生 Linux runner 分别构建，只以 digest 上传候选；从 GHCR 拉取**同一个摘要**，运行既有合成容器验收（初始化、认证／HTTPS、重启、v2 资料、WAL 备份／恢复、旧库迁移与失败退出）。
6. 只有两种架构都通过，才组合版本 manifest，生成 GitHub **draft release** 和 `release-manifest.json`。其中绑定源码 commit、各平台验过的 digest、总 digest、数据契约与 Actions 链接；生产部署固定记为 not_run。
7. 用户审核发布说明后发布 draft。可手动运行：`gh workflow run release.yml --ref main -f tag=vX.Y.Z`。该命令上传镜像与创建 draft，须在发布授权内执行。

原生构建节省仿真时间；日志／摘要回执短期保留，Release manifest 长期保存。buildx provenance／SBOM 随 OCI 镜像保存；这不代表开通了私有仓库受套餐限制的 GitHub artifact attestation 或漏洞扫描。

两个架构都未通过前，GHCR 可能已有无版本标签的候选 digest；它们不是可部署正式版本。失败后先查看具体 job，修复后重新检查；不覆盖已发布 tag，不自动删除候选或历史镜像。版本镜像已生成而 draft 创建失败时，保留摘要并补建绑定同一 commit 的 draft，不把新构建覆盖同版本。

## 6. 更新现用服务

镜像发布不持有 NAS／VPS 的 SSH、应用 token、数据库、备份或 Docker socket。没有自动生产部署、Watchtower 或自托管生产 runner。当前 NAS 配置由 Homelab 管理，更新时先读其 AGENTS；本轮不修改该仓库或在线服务。

授权更新时由 Agent 完成：

1. 从 Release manifest 选定 digest，核对当前运行版本、数据变化与配置变化；私有镜像拉取凭据通过原部署渠道提供，不从仓库或聊天查找秘密。
2. 使用数据库副本演练迁移与恢复。副本实例关闭自动同步、Webhook 接收与远端写入，使用隔离目录／端口。
3. 保存当前镜像、配置与一致性备份；确认需要的停写窗口。**现有容器入口会在启动时备份并迁移**，因此在批准升级前不能让新镜像挂载现用目录。
4. 停止旧实例写入，按计划切换镜像／数据，等待健康检查，再验证登录、关键读写和保留资料。记录实际部署 commit／digest、数据库 revision、备份与验证范围。
5. 更新 Issue 的上线结果及部署记录，再关闭。只打 Release 标签不算用户已用上新版。

根目录 [registry overlay 示例](../compose.registry.example.yaml) 可供新部署参考：在现有 Compose 后追加、设置 `ANITRACE_IMAGE=ghcr.io/owner/anitrace@sha256:...` 并使用 `--no-build`；不是 NAS 现用配置的替换文件。Docker 登录只在运行主机上通过批准的渠道进行。

## 7. 大重做和恢复

允许更换前后端、数据库、数据结构和导出格式。先约定需要保留的资料，再实现旧格式读取／转换并验证信息和关联；不能为了维持旧表阻止新设计，也不能默默丢弃旧资料。

大改使用独立数据目录／实例；用副本验证后，在停写窗口做最终转换再切换。旧实例与旧资料保留到用户明确允许清理。代码回退不能撤销数据库变化，也不能撤销 Bangumi 等远端操作。

兼容数据变化才可直接切回旧镜像；破坏性变化优先前向修复，必要时按已验证的恢复方案切回旧镜像与旧数据。恢复备份后的新增记录须明确迁回、归档或由用户决定取舍，不能自动覆盖。具体一致性与 session／未决操作规则见 [07](07-operations.md) 和 [18](18-container-runbook.md)。

## 8. 成本、配置与事实边界

- CI 不消耗 AI 订阅额度；私有仓库 runner、缓存／artifacts 与私有 Packages 有独立配额／计费。不开付费功能，不增加预算，不假定免费额度无限。账户级硬预算需要在 Billing 核对后设置；仓库脚本不擅自改共享账户账单。
- CI 取消同一分支过时运行；双架构只在手动发布时构建；依赖每周分组提交，回执 7 天，日志／仓库 artifacts 配置短期保留。
- Dependabot alerts／security updates 能用时启用，但不能把版本更新配置等同于已完成漏洞扫描；CodeQL、Environment 审批等若未启用明确记录。
- 远端仓库、标签、Project、分支规则、CI、GHCR、Release、生产部署分别验收。能力不存在或权限不足时保留失败证据，不借升级套餐、扩大 token 或关闭检查来伪造闭环。

核实依据：[GitHub 镜像发布](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images)、[GHCR](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)、[Environment 套餐边界](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)、[Actions 配额](https://docs.github.com/en/actions/concepts/billing-and-usage)。
