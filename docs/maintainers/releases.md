# 发布、部署与恢复

源码合并、镜像准备、Release 发布、生产生效是四个事件。普通 PR 不构建双架构镜像，源码和文档变化也不要求每次发版。根据使用需要批量发布；保持 main 可交付，而非每次提交都立即上线。

## 发布批次与完成条件

用户决定实现什么，Agent 决定常规工程与交付步骤。选定应用功能／修复默认包括既有 NAS 服务的构建、发布、一致性备份、隔离演练、短时切换、线上回验和记录，不再等第二次“上线”指令；用户明确“只做本地”“先不部署”时遵守该限制。删除资料、轮换秘密、改 DNS／安全组、扩大外部业务写入等仍按具体范围执行。

- 纯文档／调查／不影响运行产物的工具改动不构建镜像。微小低风险应用改动可与同主题已选工作攒批，共用 PR／CI 和一次发布；必要验证不省略。
- 已形成可用的用户可见功能批次、影响现用体验的修复或安全／数据正确性修复，本轮主动发布并部署；不能为了等未知后续需求无限积压，也不为了攒批实施 Ready 中未选功能。
- 待批时写清已合入／已提交位置、当前运行版本差异、检查、攒批原因与下一次触发条件；应用 Issue 保持 Doing。需要把源码和上线拆成独立任务时须有用户明确选择，关联发布任务继续追踪。
- 发布通过不等于部署通过。完成时读取 NAS 实际 image ID／digest 与源码 revision，检查 HTTPS、认证、关键用户路径、业务资料保留和本批修复；把“源码完成／已发布／已部署／线上已验”分别写回记录。
- 自动由当前 Agent 执行，不要求向 GitHub 提供生产秘密，不建立后台 Agent、定时部署或 Watchtower。会话因真实阻碍结束时保留可恢复交接，不虚构以后会自动运行。

## 版本与记录归属

- 版本按交付内容与公开行为选择，不按提交数、Issue数、Agent轮次或代码量选择；只在形成实际发布批次时统一更新应用版本。纯文档、调查、普通提交不发应用版本，同一批已选修复共用一个版本。
- 修复已有需求的漏场景、错误结果或回归，且API/资料兼容时递增patch，例如本次多季漏关联 `0.3.0 → 0.3.1`；不能把返工或补测试包装成新minor。新增独立用户能力才递增minor并将patch归零。
- 当前 `0.x` 的不兼容API/导出/资料语义变化递增minor，并明确破坏点、迁移和回退；稳定 `1.x` 以后此类变化递增major。数据库版本独立用Alembic，不能根据迁移数量猜应用版本。此处是本项目对[SemVer](https://semver.org/lang/zh-CN/)开发阶段规则的具体约定，不能只凭“0.x可变化”随意跳号。
- 从v0.3.1起，发布JSON须包含 `base_tag`、`change_type`（fix/feature/breaking）和具体 `version_reason`。校验器要求基线为最近上一份发布输入、增量与类型匹配且理由非空；准备发布时另核对GitHub实际最近正式Release及线上版本，说明二者差异。历史已发布输入不补写新字段、不重写旧tag/镜像。
- `.github/releases/vX.Y.Z.json` 与 Markdown 是版本候选的唯一发布输入；不再手工维护第二份 CHANGELOG。已发布版本不改写，修复用新版本。
- PR 写本次改变；Release 汇总用户可见变化、来源 PR、已知限制、数据／配置与恢复计划。自动生成 release notes 可辅助汇总，不能省略迁移说明。
- Release manifest 绑定源码、镜像 digest、迁移和导出版本；实际部署记录属于 Homelab，AniTrace 的 STATUS 只保留摘要和可追溯入口。
- 未启用 GitHub Deployments 自动记录；如将来接入，只在真实切换结果后报告 success，不把创建 Release 当部署成功，不把服务器凭据放进源码 CI。

应用功能／修复默认在上线回验后关闭；纯文档／调查按其验收结束。准备发布时，比较上次实际部署的源码 commit 与目标 commit，结合关联 PR 汇总未上线变化；第一次接手先核对实际部署记录，不从最新 Release 推断线上。只有发布本身需要跨会话推进时才开一个发布／部署任务，集中追踪版本与验收，不让每条已完成开发的 Issue 都等待部署。

## 准备版本与镜像

普通提交只运行源码 CI，不构建／发布双架构镜像。准备发布时：

1. Agent 更新应用版本：backend pyproject 与 uv.lock、frontend package.json、OpenAPI 和备份 manifest 的 application_version。按当前 Issue／工作计划更新受影响验收，不冻结旧模型。
2. 新建 `.github/releases/vX.Y.Z.json` 与同名 Markdown。填写上一正式发布、变化类型与版本选择理由、当前迁移 head、导出版本、`none/additive/breaking` 数据变化、迁移与恢复说明；JSON 无凭据、用户数据或服务器路径。
3. `scripts/release_metadata.py` 核对版本、Schema、迁移 head 和说明。它拒绝不合法版本和混合来源的镜像回执；不对运行数据库做迁移。
4. 将经过检查的候选按默认源码交付流程送到 main；选定发布目标后由 Agent 运行 **Prepare release**，选择 main 与版本号：`gh workflow run release.yml --ref main -f tag=vX.Y.Z`。该操作上传镜像并创建草稿；它拒绝非 main 分支、已有 Git tag 和已有镜像版本，不自动推 `latest`。
5. 源码检查通过后，在 GitHub 的两种原生 Linux runner 分别构建，只以 digest 上传候选；从 GHCR 拉取**同一个摘要**，运行既有合成容器验收（初始化、认证／HTTPS、重启、v2 资料、WAL 备份／恢复、旧库迁移与失败退出）。
6. 只有两种架构都通过，才组合版本 manifest，生成 GitHub **draft release** 和 `release-manifest.json`。其中绑定源码 commit、各平台验过的 digest、总 digest、数据契约与 Actions 链接；生产部署固定记为 not_run。
7. 核对生成的 manifest 与发布说明后，按发布授权发布已经生成的 draft；不要再次运行 Prepare release 来发布已有草稿。

原生构建节省仿真时间；日志／摘要回执短期保留，Release manifest 长期保存。buildx provenance／SBOM 随 OCI 镜像保存；这不代表开通了私有仓库受套餐限制的 GitHub artifact attestation 或漏洞扫描。

两个架构都未通过前，GHCR 可能已有无版本标签的候选 digest；它们不是可部署正式版本。失败后先查看具体 job，修复后重新检查；不覆盖已发布 tag，不自动删除候选或历史镜像。版本镜像已生成而 draft 创建失败时，保留摘要并补建绑定同一 commit 的 draft，不把新构建覆盖同版本。

## 私有镜像转运到 NAS

发布机或 NAS 的现有 GitHub 登录可能没有 `read:packages`，不能把 Docker 登录成功当成可以读取私有镜像。此时由 Agent 运行 **Export tested release image**：`gh workflow run transfer.yml --ref main -f tag=vX.Y.Z -f arch=amd64`。

该流程只下载既有 Release manifest，严格核对仓库、版本、两架构通过回执与源码一致，按平台摘要拉取；检查镜像源码／版本／架构标签后导出，不重建。权限仅为仓库 contents/read 与 packages/read，不持有生产秘密。生成私有 artifact `release-image-amd64`，含压缩镜像和 image ID／源码／原摘要／tar SHA-256 回执，三天后过期；长期依据仍是 Release manifest。

下载后先验证压缩包 SHA-256，再传 NAS 加载，核对加载后的 image ID 与源码／版本；固定该 image ID 运行并在 Homelab 记录其对应的原平台摘要。此路径不要求给 NAS 新增 registry 凭据，也不允许拿本机另一次重建冒充 CI 验过的镜像。相同已验版本可重复导出，不能覆盖 Release 版本或绕过备份、隔离演练与线上回验。

## 更新现用服务

镜像发布不持有 NAS／VPS 的 SSH、应用 token、数据库、备份或 Docker socket。没有自动生产部署、Watchtower 或自托管生产 runner。当前 NAS 配置由 Homelab 管理，更新时先读其 AGENTS；每次生产更新均单独核对该仓库和实际运行状态。

用户选定应用功能即包含常规更新授权，由 Agent 完成：

1. 从 Release manifest 选定 digest，核对当前运行版本、数据变化与配置变化；私有镜像拉取凭据通过原部署渠道提供，不从仓库或聊天查找秘密。
2. 使用数据库副本演练迁移与恢复。副本实例关闭自动同步、Webhook 接收与远端写入，使用隔离目录／端口。
3. 保存当前镜像、配置与一致性备份；确认需要的停写窗口。**现有容器入口会在启动时备份并迁移**，因此在批准升级前不能让新镜像挂载现用目录。
4. 停止旧实例写入，按计划切换镜像／数据，等待健康检查，再验证登录、关键读写和保留资料。记录实际部署 commit／digest、数据库 revision、备份与验证范围。
5. 更新部署记录与关联 PR／版本的上线结果；若有专门的发布任务或要求生产验收的 Issue，此时完成并关闭。只打 Release 标签不算用户已用上新版。

根目录 [registry overlay 示例](../../compose.registry.example.yaml) 可供新部署参考：在现有 Compose 后追加、设置 `ANITRACE_IMAGE=ghcr.io/owner/anitrace@sha256:...` 并使用 `--no-build`；不是 NAS 现用配置的替换文件。Docker 登录只在运行主机上通过批准的渠道进行。

## 大重做和恢复

允许更换前后端、数据库、数据结构和导出格式。先约定需要保留的资料，再实现旧格式读取／转换并验证信息和关联；不能为了维持旧表阻止新设计，也不能默默丢弃旧资料。

大改使用独立数据目录／实例；用副本验证后，在停写窗口做最终转换再切换。旧实例与旧资料保留到用户明确允许清理。代码回退不能撤销数据库变化，也不能撤销 Bangumi 等远端操作。

兼容数据变化才可直接切回旧镜像；破坏性变化优先前向修复，必要时按已验证的恢复方案切回旧镜像与旧数据。恢复备份后的新增记录须明确迁回、归档或由用户决定取舍，不能自动覆盖。具体一致性与 session／未决操作规则见 [运维与恢复](../guides/operations.md) 和 [容器手册](../guides/containers.md)。

## 失败后的判断

CI 失败留在分支修复；镜像验收失败不发布版本标签；草稿创建失败核对已有 digest 后补登记，不覆盖同版本。部署失败先依据备份与数据兼容性决定前向修复或恢复。不要重建一个同名 tag 的不同镜像掩盖失败。

发布前核对 [验证规范](verification.md) 和 [容器手册](../guides/containers.md)。当前发布流程的实测范围见 [STATUS](../STATUS.md)，不能将历史证据当新版本验收。
