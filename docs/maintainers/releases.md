# 发布、部署与恢复

源码合并、镜像准备、Release 发布、生产生效是四个事件。普通 PR 不构建双架构镜像，源码和文档变化也不要求每次发版。根据使用需要批量发布；保持 main 可交付，而非每次提交都立即上线。

## 发布批次与完成条件

用户决定实现什么，Agent 决定常规工程与交付步骤。选定应用功能／修复默认包括现有 Ten0 服务的构建、发布、一致性备份、隔离演练、短时切换、线上回验和记录，不再等第二次“上线”指令；用户明确“只做本地”“先不部署”时遵守该限制。删除资料、轮换秘密、改 DNS／安全组、扩大外部业务写入等仍按具体范围执行。

- 纯文档／调查／不影响运行产物的工具改动不构建镜像。微小低风险应用改动可与同主题已选工作攒批，共用 PR／CI 和一次发布；必要验证不省略。
- 已形成可用的用户可见功能批次、影响现用体验的修复或安全／数据正确性修复，本轮主动发布并部署；不能为了等未知后续需求无限积压，也不为了攒批实施 Ready 中未选功能。
- 待批时写清已合入／已提交位置、当前运行版本差异、检查、攒批原因与下一次触发条件；应用 Issue 保持 Doing。需要把源码和上线拆成独立任务时须有用户明确选择，关联发布任务继续追踪。
- 发布通过不等于部署通过。完成时读取 Ten0 实际 image ID／digest 与源码 revision，检查 HTTPS、认证、关键用户路径、业务资料保留和本批修复；把“源码完成／已发布／已部署／线上已验”分别写回记录。
- 自动由当前 Agent 执行，不要求向 GitHub 提供生产秘密，不建立后台 Agent、定时部署或 Watchtower。会话因真实阻碍结束时保留可恢复交接，不虚构以后会自动运行。

## 版本与记录归属

### 发版前盘点本地分支

取版本号前先运行 `git fetch --prune origin`、`git worktree list` 和 `git branch --no-merged origin/main`。逐个核对分支独有提交及所在工作区的未提交修改。除用户明确要求暂缓的分支外，本地待合并的改动都纳入本次发布，按依赖顺序完成验证、PR、CI 并合入 main。不同主题可以分开审查，共用一次发布。

合并后再次同步并盘点，按上一正式版到最终 main 的整批变化取号。上线回验完成后，检查 `git branch --merged origin/main`，清理已合入的本地主题分支和临时 worktree，保留未提交资料，具体见 [Git 工作流](git.md#5-pr-与合并)。

### 什么时候取号

日常迭代用 Git commit 标识；等本批要交给使用者、制作正式镜像时才取一次应用版本。可以一天发几个 patch，也可以多个 PR 合发一版。修复阻塞使用、资料正确性或安全的问题可以当即发 patch。纯文档、测试、CI、发布规则等维护改动直接合并。重新部署同一镜像沿用原版本和 digest；交付修改后的程序或运行依赖时使用新版本。用户选定功能的上线时机仍按上面的发布批次执行。

### 从上一正式版判断

以 GitHub 最近正式 Release 的源码到候选 commit 的**整批差异**为准。先检查已有调用、资料和配置升级后能否继续使用，再看使用者能否完成一种以前做不了的任务。逐项分类，取其中影响最大的一项，低位归零。同一批十个 patch 仍是一个 patch。提交前缀、Issue 数量、代码行数和 Alembic revision 都不能代替这两步判断。

| 0.x 阶段的实际变化 | 发布清单 `change_type` | 从 `0.4.0` 起的示例 |
|---|---|---|
| 恢复原有行为，或修复性能、正确性、安全问题 | `fix` | `0.4.1`。搜索结果加入想看后及时显示已确认状态 |
| 用户仍在做同一件事，已有流程变得更方便；也包括需要单独发布的兼容运行依赖更新 | `improvement` | `0.4.1`。收藏列表加排序／筛选，资源链接显示标题，展开后保留勾选 |
| 新增一种可以独立使用、验收的工作流，发布说明能说清原先做不到的结果 | `feature` | `0.5.0`。例如第一次支持从 Emby 预览旧播放并确认为本地观看记录 |
| 已支持的 API 调用、配置、资料导入或资料语义不再兼容，使用者或调用方需要调整 | `breaking` | `0.5.0`。例如自动关联由同步响应改成异步任务，旧客户端必须改为查询任务 |
| 决定对外承诺稳定的接口、资料读写及升级兼容范围，在发布说明列明承诺 | `stable` | 首次 `1.0.0`。由维护者明确作出该决定 |

**边界实例。** 首次提供观看历史导入是独立工作流；已有导入器多一个筛选项属于兼容改善。给收藏查询加可选排序参数、后台加可空缓存列，旧调用和旧资料仍可使用，在 0.x 可随改善走 patch。若原有默认行为或字段含义改变到旧调用会得出错误结果，即使只改一行也走 breaking。迁移风险、备份和回退要求单独填写；旧镜像无法直接打开升级后的库，需要在回退说明写明。

进入 1.x 后按已承诺的公开契约执行 SemVer。兼容修复和仅影响界面的微调走 patch；向公开 API 添加兼容功能或宣布弃用，以及新增独立工作流，走 minor；破坏兼容走 major。比如同一个新增可选 API 参数，在 1.x 属于公开 API 扩展，归 `feature`。1.0.0 后 `stable` 不再用于升号。

**每次发版留一句可审查的理由。** 在已有 `version_reason` 写清上一正式版、改变了哪个用户任务或契约、据此升哪一位。例如「相对 v0.4.0，收藏页多一种筛选，旧请求和资料仍可用，按已有流程改善发 v0.4.1」。若判为 minor，直接写出新增工作流或旧调用失效的位置。CI 校验基线、类型、数字和破坏性资料变更的一致性，PR 自审判断归类是否符合实际差异。

### 用历次发布校准

- v0.2.0 首次交付自动媒体关联。v0.3.0 更换关联 API 的交互协议，旧客户端需调整。这两批都有升 minor 的依据。[v0.2.0 说明](../../.github/releases/v0.2.0.md) · [v0.3.0 说明](../../.github/releases/v0.3.0.md)
- v0.3.1 补上多季漏关联，v0.3.2 缩短收藏确认等待。两次都修复已有能力，patch 合适。[v0.3.1 说明](../../.github/releases/v0.3.1.md) · [v0.3.2 说明](../../.github/releases/v0.3.2.md)
- v0.4.0 当时将排序判为独立能力。按现行口径，#16、#10、#20 都改善已有流程，若从当时的 v0.3.2 重做选择，应合发 **v0.3.3**。已发布的 v0.4.0 仍是后续取号的基线。[原发布输入](../../.github/releases/v0.4.0.json)

**选择依据。** SemVer 将 0.x 定为初始开发期，1.0.0 才定义稳定公开 API。开发阶段我们用第三位承载日常迭代，第二位提示工作流或兼容边界变化。CalVer 更适合主要用版本表达交付日期的项目；AniTrace 已在 Release 里记录日期，用三段号表达升级影响更有用。[SemVer 第 3–8 条](https://semver.org/lang/zh-CN/) · [CalVer](https://calver.org/)

有两个贴近本项目的实践样本。个人媒体界面 ScreenHarbour 自述使用 vibe coding，它在 0.2.55 预发布中修复返回首页的位置恢复。自托管工具 Beszel 的 0.21.2 则给现有详情页加了告警设置菜单。成熟应用也会把新排序和多项 API 功能合发一个 minor，例如 linkding 1.46.0。这些是具体批次的观察，不能据此认定所有项目采用同一规则。[ScreenHarbour](https://github.com/jampez77/ScreenHarbour) · [0.2.55 说明](https://github.com/jampez77/ScreenHarbour/releases/tag/v0.2.55) · [Beszel 0.21.2](https://github.com/henrygd/beszel/releases/tag/v0.21.2) · [linkding 1.46.0](https://github.com/sissbruecker/linkding/releases/tag/v1.46.0)

### 发布记录

- `.github/releases/vX.Y.Z.json` 与 Markdown 是版本候选的唯一发布输入；不再手工维护第二份 CHANGELOG。已发布版本不改写，修复用新版本。
- PR 写本次改变；Release 汇总用户可见变化、来源 PR、已知限制、数据／配置与恢复计划。自动生成 release notes 可辅助汇总，不能省略迁移说明。
- Release manifest 绑定源码、镜像 digest、迁移和导出版本；实际部署记录属于 Homelab，AniTrace 的 STATUS 只保留摘要和可追溯入口。
- 未启用 GitHub Deployments 自动记录；如将来接入，只在真实切换结果后报告 success，不把创建 Release 当部署成功，不把服务器凭据放进源码 CI。

应用功能／修复默认在上线回验后关闭；纯文档／调查按其验收结束。准备发布时，比较上次实际部署的源码 commit 与目标 commit，结合关联 PR 汇总未上线变化；第一次接手先核对实际部署记录，不从最新 Release 推断线上。只有发布本身需要跨会话推进时才开一个发布／部署任务，集中追踪版本与验收，不让每条已完成开发的 Issue 都等待部署。

## 准备版本与镜像

普通提交只运行源码 CI，不构建／发布双架构镜像。准备发布时：

1. Agent 更新应用版本：backend pyproject 与 uv.lock、frontend package.json、OpenAPI 和备份 manifest 的 application_version。按当前 Issue／工作计划更新受影响验收，不冻结旧模型。
2. 新建 `.github/releases/vX.Y.Z.json` 与同名 Markdown。按上述判据填写上一正式发布、变化类型与版本选择理由、当前迁移 head、导出版本、`none/additive/breaking` 数据变化、迁移与恢复说明；JSON 无凭据、用户数据或服务器路径。
3. `scripts/release_metadata.py` 核对版本、Schema、迁移 head 和说明。正式发布必须与当前迁移 head 一致。日常源码 CI 使用 `--source-check`，允许已打标签且清单内容未变的上一版之后积累迁移；本地若缺少该标签，可运行 `git fetch origin tag vX.Y.Z` 取得对应正式版本再检查。Prepare release 另外核对 `base_tag` 与 GitHub 最近正式发布一致。
4. 将经过检查的候选按默认源码交付流程送到 main；选定发布目标后由 Agent 运行 **Prepare release**，选择 main 与版本号：`gh workflow run release.yml --ref main -f tag=vX.Y.Z`。该操作上传镜像并创建草稿；它拒绝非 main 分支、已有 Git tag 和已有镜像版本，不自动推 `latest`。
5. 源码检查通过后，在 GitHub 的两种原生 Linux runner 分别构建，只以 digest 上传候选；从 GHCR 拉取**同一个摘要**，运行既有合成容器验收（初始化、认证／HTTPS、重启、v2 资料、WAL 备份／恢复、旧库迁移与失败退出）。
6. 只有两种架构都通过，才组合版本 manifest，生成 GitHub **draft release** 和 `release-manifest.json`。其中绑定源码 commit、各平台验过的 digest、总 digest、数据契约与 Actions 链接；生产部署固定记为 not_run。
7. 核对生成的 manifest 与发布说明后，按发布授权发布已经生成的 draft；不要再次运行 Prepare release 来发布已有草稿。
8. 正式发布触发 **Publish latest image tag**，核对 GitHub 最新正式版的镜像索引后更新 GHCR 的 `latest`。回读摘要应与该版 release manifest 一致。需要重试时从 main 手动运行 `latest.yml`。Ten0 在 `~/Services/anitrace` 通过 `sudo docker compose pull` 拉取正式镜像。核对摘要并完成下述备份和切换准备后，执行 `sudo docker compose up -d --pull never --wait`。

原生构建节省仿真时间；日志／摘要回执短期保留，Release manifest 长期保存。buildx provenance／SBOM 随 OCI 镜像保存；这不代表开通了私有仓库受套餐限制的 GitHub artifact attestation 或漏洞扫描。

两个架构都未通过前，GHCR 可能已有无版本标签的候选 digest；它们不是可部署正式版本。失败后先查看具体 job，修复后重新检查；不覆盖已发布 tag，不自动删除候选或历史镜像。版本镜像已生成而 draft 创建失败时，保留摘要并补建绑定同一 commit 的 draft，不把新构建覆盖同版本。

## Ten0 无法直接拉取镜像时的转运

Ten0 通常由 Compose 直接拉取 GHCR 的 `latest`。若 Ten0 无法读取私有包，在有仓库访问权限的发布机上运行 **Export tested release image** 工作流。Ten0 使用 amd64，命令为 `gh workflow run transfer.yml --ref main -f tag=vX.Y.Z -f arch=amd64`。

该流程只下载既有 Release manifest，核对 GitHub 仓库全名（忽略大小写，兼容改名前的清单），严格核对版本、两架构通过回执与源码一致，按平台摘要拉取；检查镜像源码／版本／架构标签后导出，不重建。权限仅为仓库 contents/read 与 packages/read，不持有生产秘密。生成私有 artifact `release-image-amd64`，含压缩镜像和 image ID／源码／原摘要／tar SHA-256 回执，三天后过期；长期依据仍是 Release manifest。

下载后按 `transfer-receipt.json` 校验压缩包 SHA-256，将同一包传至 Ten0 并用 `sudo docker load -i image.tar.gz` 加载。核对 image ID、源码版本和架构与回执一致后，为该镜像打上现有 Compose 使用的 `ghcr.io/ogas1024/anitrace:latest` 标签。按下节完成备份，在服务目录用 `sudo docker compose up -d --pull never --wait` 启动，记录运行 image ID 与原平台摘要。相同已验版本可重复导出，不能覆盖 Release 版本或绕过备份、隔离演练与线上回验。

## 更新现用服务

镜像发布不持有 Ten0 的 SSH、应用 token、数据库、备份或 Docker socket。没有自动生产部署、Watchtower 或自托管生产 runner。当前 Ten0 配置由 Homelab 管理，更新时先读其 AGENTS；每次生产更新均单独核对该仓库和实际运行状态。

用户选定应用功能即包含常规更新授权，由 Agent 完成：

1. 核对 latest 与正式 Release manifest 的摘要，核对当前运行版本、数据变化与配置变化；私有镜像拉取凭据通过原部署渠道提供，不从仓库或聊天查找秘密。
2. 使用数据库副本演练迁移与恢复。副本实例关闭自动同步、Webhook 接收与远端写入，使用隔离目录／端口。
3. 保存当前镜像、配置与一致性备份；确认需要的停写窗口。**现有容器入口会在启动时备份并迁移**，因此在批准升级前不能让新镜像挂载现用目录。
4. 停止旧实例写入，按计划切换镜像／数据，等待健康检查，再验证登录、关键读写和保留资料。记录实际部署 commit／digest、数据库 revision、备份与验证范围。
5. 更新部署记录与关联 PR／版本的上线结果；若有专门的发布任务或要求生产验收的 Issue，此时完成并关闭。只打 Release 标签不算用户已用上新版。

根目录 [registry overlay 示例](../../compose.registry.example.yaml) 可供新部署参考：在现有 Compose 后追加、设置 `ANITRACE_IMAGE=ghcr.io/owner/anitrace@sha256:...` 并使用 `--no-build`；不是 Ten0 现用配置的替换文件。Docker 登录只在运行主机上通过批准的渠道进行。

## 大重做和恢复

允许更换前后端、数据库、数据结构和导出格式。先约定需要保留的资料，再实现旧格式读取／转换并验证信息和关联；不能为了维持旧表阻止新设计，也不能默默丢弃旧资料。

大改使用独立数据目录／实例；用副本验证后，在停写窗口做最终转换再切换。旧实例与旧资料保留到用户明确允许清理。代码回退不能撤销数据库变化，也不能撤销 Bangumi 等远端操作。

兼容数据变化才可直接切回旧镜像；破坏性变化优先前向修复，必要时按已验证的恢复方案切回旧镜像与旧数据。恢复备份后的新增记录须明确迁回、归档或由用户决定取舍，不能自动覆盖。具体一致性与 session／未决操作规则见 [运维与恢复](../guides/operations.md) 和 [容器手册](../guides/containers.md)。

## 失败后的判断

CI 失败留在分支修复；镜像验收失败不发布版本标签；草稿创建失败核对已有 digest 后补登记，不覆盖同版本。部署失败先依据备份与数据兼容性决定前向修复或恢复。不要重建一个同名 tag 的不同镜像掩盖失败。

发布前核对 [验证规范](verification.md) 和 [容器手册](../guides/containers.md)。当前发布流程的实测范围见 [STATUS](../STATUS.md)，不能将历史证据当新版本验收。
