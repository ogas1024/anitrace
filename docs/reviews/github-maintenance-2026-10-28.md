# GitHub 维护流程验收

日期：2026-10-28。范围：将 AniTrace 建成适合个人长期维护、频繁更新、手机反馈的 GitHub 仓库；用户选择私有仓库与私有镜像。生产更新、远端 Bangumi／Emby 写入、Homelab 修改不在本轮范围。

## 范围与预期

- Issue 最少只需一段原话，新反馈只打 Inbox 标签，不启动开发或付费 AI。
- CI 覆盖已有源码与契约检查，工作流固定 Action SHA、只授予各 job 所需权限。
- 手动镜像发布绑定源码、两种原生架构的实际容器验收与 digest；生成 draft release，生产独立授权。
- 新旧数据与重构恢复进入发布说明，不将 tag／镜像发布误报为部署完成。
- GitHub Project、分支规则等受权限／套餐限制的远端能力按实际结果记录。

## 当前证据

本地检查已完成，远端配置／运行结果在后续追加。同一 Agent 自审，无独立审查。

- 后端：471 passed，1 条已有 Starlette/httpx 弃用提示；前端：53 passed，构建通过，保留已有 bundle 体积提示。
- 新增发布输入与回执边界：3 项 unittest 通过，拒绝非法／错版本 tag、缺平台／重复平台、混合 commit、失败验收和非法 digest。
- actionlint v1.7.12 通过；下载包校验和与官方 checksum 一致。ShellCheck、git diff --check 通过。
- 文档／v1、v2 Schema：471 个本地链接与正反向示例通过。完整 manifest／发布说明生成也用两平台合成回执实测通过，未进行发布。
- 当前 arm64 本机镜像构建检查／实际构建通过；独立临时合成库的容器验收通过，证据目录 `anitrace-container-pendyi7n`。覆盖 HTTPS 认证／Origin、重启、v2 历史逐值保留、WAL 一致性备份／隔离恢复、session 撤销、0004→0008 入口备份迁移、未知迁移失败停止和 SIGTERM。
- 容器检查首次发现正式 v2 合成示例未显式列出 H02/H05 的 4 个空集合，导致导出逐值比较失败。补齐 `intents/emby_mappings/emby_evidence/emby_requests` 后重新运行整个容器闭环通过；没有放宽断言、改迁移或读取现用数据。
- 本地后端 CI 命令首次在根目录运行造成 app 导入失败，已改为 backend 工作目录并完整重跑 471 项。
- 首次上传前检查 1295 个 Git 历史路径，未发现 secrets／运行数据／数据库／备份／.recovery／依赖目录的受保护路径。检查不读取用户秘密文件。
- GitHub Projects 查询被现有凭据的 scopes 拒绝：缺 `read:project`／`project`。未扩大权限，标签列表可用；未宣称已创建看板。
- 已创建私有远端 `ogas1024/AniTrace` 并上传主线；11 个维护标签、只读默认 workflow token、禁止 workflow 批准 PR、Dependabot alerts／security updates 已通过 API 应用。
- 反馈 [Issue #1](https://github.com/ogas1024/AniTrace/issues/1) 保存手机聊天入口原始需求，未分配 Agent。独立 [Inbox run](https://github.com/ogas1024/AniTrace/actions/runs/40660453216) 成功，自动加入 `stage:inbox`；未触发源码 CI 或开发。
- GitHub 连接插件对新私有仓库创建 Issue 返回 404，已用 gh CLI 保存；连接插件／手机侧的仓库授权仍待核对，不能把 CLI 成功称为插件已接通。
- 为避免文档维护重复运行整套应用测试，新增整个 push／PR diff 的检查范围选择；运行时／共享契约／工作流变化与未知基线仍全量。相关边界共 6 项 unittest 和 actionlint 通过，下一轮 PR 验证云端。
