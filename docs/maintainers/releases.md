# 发布、部署与恢复

源码合并、镜像准备、Release 发布、生产生效是四个事件。普通 PR 不构建双架构镜像，源码和文档变化也不要求每次发版。根据使用需要批量发布；保持 main 可交付，而非每次提交都立即上线。

## 版本与记录归属

- 当前使用 `0.x.y`：修复递增 patch，功能／重大行为变化递增 minor；即使 0.x 也明确标注破坏性变化与迁移要求。版本号不能代替兼容性说明。
- `.github/releases/vX.Y.Z.json` 与 Markdown 是版本候选的唯一发布输入；不再手工维护第二份 CHANGELOG。已发布版本不改写，修复用新版本。
- PR 写本次改变；Release 汇总用户可见变化、来源 PR、已知限制、数据／配置与恢复计划。自动生成 release notes 可辅助汇总，不能省略迁移说明。
- Release manifest 绑定源码、镜像 digest、迁移和导出版本；实际部署记录属于 Homelab，AniTrace 的 STATUS 只保留摘要和可追溯入口。
- 未启用 GitHub Deployments 自动记录；如将来接入，只在真实切换结果后报告 success，不把创建 Release 当部署成功，不把服务器凭据放进源码 CI。

普通开发 Issue 在合并后关闭，表示开发已完成。准备发布时，比较上次实际部署的源码 commit 与目标 commit，结合关联 PR 汇总未上线变化；第一次接手先核对实际部署记录，不从最新 Release 推断线上。只有发布本身需要跨会话推进时才开一个发布／部署任务，集中追踪版本与验收，不让每条已完成开发的 Issue 都等待部署。

## 准备版本与镜像

普通提交只运行源码 CI，不构建／发布双架构镜像。准备发布时：

1. Agent 更新应用版本：backend pyproject 与 uv.lock、frontend package.json、OpenAPI 和备份 manifest 的 application_version。按当前 Issue／工作计划更新受影响验收，不冻结旧模型。
2. 新建 `.github/releases/vX.Y.Z.json` 与同名 Markdown。填写当前迁移 head、导出版本、`none/additive/breaking` 数据变化、迁移与恢复说明；JSON 无凭据、用户数据或服务器路径。
3. `scripts/release_metadata.py` 核对版本、Schema、迁移 head 和说明。它拒绝不合法版本和混合来源的镜像回执；不对运行数据库做迁移。
4. 将经过检查的候选按默认源码交付流程送到 main；选定发布目标后由 Agent 运行 **Prepare release**，选择 main 与版本号：`gh workflow run release.yml --ref main -f tag=vX.Y.Z`。该操作上传镜像并创建草稿；它拒绝非 main 分支、已有 Git tag 和已有镜像版本，不自动推 `latest`。
5. 源码检查通过后，在 GitHub 的两种原生 Linux runner 分别构建，只以 digest 上传候选；从 GHCR 拉取**同一个摘要**，运行既有合成容器验收（初始化、认证／HTTPS、重启、v2 资料、WAL 备份／恢复、旧库迁移与失败退出）。
6. 只有两种架构都通过，才组合版本 manifest，生成 GitHub **draft release** 和 `release-manifest.json`。其中绑定源码 commit、各平台验过的 digest、总 digest、数据契约与 Actions 链接；生产部署固定记为 not_run。
7. 核对生成的 manifest 与发布说明后，按发布授权发布已经生成的 draft；不要再次运行 Prepare release 来发布已有草稿。

原生构建节省仿真时间；日志／摘要回执短期保留，Release manifest 长期保存。buildx provenance／SBOM 随 OCI 镜像保存；这不代表开通了私有仓库受套餐限制的 GitHub artifact attestation 或漏洞扫描。

两个架构都未通过前，GHCR 可能已有无版本标签的候选 digest；它们不是可部署正式版本。失败后先查看具体 job，修复后重新检查；不覆盖已发布 tag，不自动删除候选或历史镜像。版本镜像已生成而 draft 创建失败时，保留摘要并补建绑定同一 commit 的 draft，不把新构建覆盖同版本。

## 更新现用服务

镜像发布不持有 NAS／VPS 的 SSH、应用 token、数据库、备份或 Docker socket。没有自动生产部署、Watchtower 或自托管生产 runner。当前 NAS 配置由 Homelab 管理，更新时先读其 AGENTS；每次生产更新均单独核对该仓库和实际运行状态。

授权更新时由 Agent 完成：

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
