# GitHub 维护流程验收

日期：2026-10-28。范围：将 AniTrace 建成适合个人长期维护、频繁更新、手机反馈的 GitHub 仓库；用户选择私有仓库与私有镜像。生产更新、远端 Bangumi／Emby 写入、Homelab 修改不在本轮范围。

## 范围与预期

- Issue 最少只需一段原话，新反馈只打 Inbox 标签，不启动开发或付费 AI。
- CI 覆盖已有源码与契约检查，工作流固定 Action SHA、只授予各 job 所需权限。
- 手动镜像发布绑定源码、两种原生架构的实际容器验收与 digest；生成 draft release，生产独立授权。
- 新旧数据与重构恢复进入发布说明，不将 tag／镜像发布误报为部署完成。
- GitHub Project、分支规则等受权限／套餐限制的远端能力按实际结果记录。

## 当前证据

源码与反馈链路已完成本地／云端验收；镜像结果见下方后续记录。同一 Agent 自审，无独立审查。

- 后端：471 passed，1 条已有 Starlette/httpx 弃用提示；前端：53 passed，构建通过，保留已有 bundle 体积提示。
- 新增发布输入与回执边界：3 项 unittest 通过，拒绝非法／错版本 tag、缺平台／重复平台、混合 commit、失败验收和非法 digest。
- actionlint v1.7.12 通过；下载包校验和与官方 checksum 一致。ShellCheck、git diff --check 通过。
- 文档／v1、v2 Schema 与正反向示例通过。修正跨仓库路径后当前 467 个本地链接，另用独立 `git archive` 检出实测通过。完整 manifest／发布说明生成也用两平台合成回执实测通过。
- 当前 arm64 本机镜像构建检查／实际构建通过；独立临时合成库的容器验收通过，证据目录 `anitrace-container-pendyi7n`。覆盖 HTTPS 认证／Origin、重启、v2 历史逐值保留、WAL 一致性备份／隔离恢复、session 撤销、0004→0008 入口备份迁移、未知迁移失败停止和 SIGTERM。
- 容器检查首次发现正式 v2 合成示例未显式列出 H02/H05 的 4 个空集合，导致导出逐值比较失败。补齐 `intents/emby_mappings/emby_evidence/emby_requests` 后重新运行整个容器闭环通过；没有放宽断言、改迁移或读取现用数据。
- 本地后端 CI 命令首次在根目录运行造成 app 导入失败，已改为 backend 工作目录并完整重跑 471 项。
- 首次上传前检查 1295 个 Git 历史路径，未发现 secrets／运行数据／数据库／备份／.recovery／依赖目录的受保护路径。检查不读取用户秘密文件。
- GitHub Projects 查询被现有凭据的 scopes 拒绝：缺 `read:project`／`project`。未扩大权限，标签列表可用；未宣称已创建看板。
- 已创建私有远端 `ogas1024/AniTrace` 并上传主线；11 个维护标签、只读默认 workflow token、禁止 workflow 批准 PR、Dependabot alerts／security updates 已通过 API 应用。
- 反馈 [Issue #1](https://github.com/ogas1024/AniTrace/issues/1) 保存手机聊天入口原始需求，未分配 Agent。独立 [Inbox run](https://github.com/ogas1024/AniTrace/actions/runs/40660453216) 成功，自动加入 `stage:inbox`；未触发源码 CI 或开发。
- GitHub 连接插件最初对新私有仓库创建 Issue 返回 404，先用 gh CLI 保存；后续已通过连接插件读取仓库／Issue 并更新正文。现象与新仓库可见性延迟一致，不能据首次 404 推定永久权限缺口；手机侧仍未验。
- 为避免文档维护重复运行整套应用测试，新增整个 push／PR diff 的检查范围选择；运行时／共享契约／工作流变化与未知基线仍全量。CI／发布／文档路径边界共 8 项 unittest 和 actionlint 通过。
- 首次[真实 CI](https://github.com/ogas1024/AniTrace/actions/runs/40660290159) 后端 471 项通过，文档检查暴露开发机外部 Homelab 绝对路径。保留来源定位文字并强化检查，拒绝仓库外文件链接；没有跳过断链。修正后 [PR #4 的全量检查](https://github.com/ogas1024/AniTrace/actions/runs/40661340998) 成功并合并，源码提交 `e3974a7b0180536fa606d4a1c890cdb3f99567b7`。
- `main-maintenance` ruleset（26025247）为 active，API 读回确认：要求 PR、`checks / Source checks`、严格最新基线，禁止强推／删除；required approving review count 为 0，没有单人必须找第二个审批者的死锁。Dependabot security updates 的读回为 enabled／未暂停；更新 PR #2/#3 已实际提出，未自动合并。
- 云端提示旧 Actions 使用 Node 20，已换为核实的 Node 24 版本／完整 SHA；PR 检查通过。本地文档测试曾因 macOS `/var` 符号链接与 `/private/var` 比较失败，已规范化测试根路径并重跑全部 8 项；未改生产数据或迁移。

## 首个真实私有镜像与草稿

[Prepare release run 40662169243](https://github.com/ogas1024/AniTrace/actions/runs/40662169243) 的 preflight、源码检查、两种原生架构候选镜像与 draft job 全部 success。每个架构实际从 GHCR 拉取刚上传的同一个 digest，再完整执行合成容器验收，最后才组合版本 manifest。

- 源码 commit：`e3974a7b0180536fa606d4a1c890cdb3f99567b7`。
- GHCR：`ghcr.io/ogas1024/anitrace:v0.1.0`。
- 组合摘要：`sha256:3f571e6771745053de1dc9e9fa31b0bd52505533f3fe7ec52d661bf9e7d56748`。
- 数据库 `0008_emby_watching`，导出 v2，本轮数据变化 none。
- GitHub [Releases](https://github.com/ogas1024/AniTrace/releases) 已实际存在 v0.1.0 draft，target commit 与上项一致；附件 `release-manifest.json` 已上传并下载核对两平台通过回执、源码、总摘要与 production_deployment=not_run。
- 使用全新空 Docker config、移除外部 auth config 环境变量后尝试按该摘要匿名读取，注册表明确拒绝认证；不是把网络错误算作私有验证通过。
- 桌面 GitHub 插件已进一步从 main 读取 AGENTS 中的收集／执行边界，更新 Issue #1 后读回成功；未再创建重复反馈，手机端尚未验收。

## 交付边界与下一步

本轮完成本地实现、签名提交、私有远端同步、实际 PR／CI／main 保护、确定性 Inbox 收集、Dependabot 接入、双架构私有镜像及 draft Release。没有独立审查、正式发布 draft、NAS／VPS 部署、生产数据升级、真实 Bangumi 收藏／章节写入、Emby Webhook 或 Homelab 修改。

Projects 因缺少独立权限没有创建；保留 Issue 标签作为当前排期入口。手机收集助手保留在 Issue #1，待用户选定实际客户端后验证，不将桌面工具成功或仓库模板存在冒充手机链路完成。不扩大账号权限、不启用付费功能、不改共享账户账单或后台启动付费 AI。
