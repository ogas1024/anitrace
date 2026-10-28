# P5 发布候选与部署方案

日期：2026-10-28。状态：**本地发布候选，尚未应用到 Homelab 或远端**。验收见[逐项记录](../../docs/reviews/p5-release-acceptance-2026-10-28.md)。

## 已准备的具体对象

| 项目 | 候选值与依据 |
|---|---|
| 运行代码 | `c17bba4`；本轮只增加验收工具、证据和部署候选，不改生产应用 |
| NAS | `Home`，`linux/x86_64`；2026-10-28 仅 SSH 只读核对 |
| 服务目录 | `/vol1/1000/Dockers/anitrace`；核对时尚不存在 |
| NAS 身份 | `1000:1001`，SSH `id` 核对；目录与 secret 必须可被该身份读取 |
| 镜像 | `anitrace:0.1.0-c17bba4-amd64`；ID 与离线包 SHA-256 见 [manifest](manifest.json) |
| 数据版本 | `0008_emby_watching`；首发独立空正式库，不搬入合成验收或 demo 数据 |
| 域名 | 用户已确认 `anitrace.ogas.work`；DNS 尚待核对／按授权配置 |
| 入口 | Ali0 的现有 Caddy `home` 宏，NAS 两个私有 overlay 地址的 `18080`；核对时端口未监听 |
| 初始连接 | 仅 Bangumi；自动同步先关闭，登录后核对身份并手动只读同步。Emby／Webhook／Agent 不在此基础配置中启用 |

[compose.yaml](compose.yaml) 是从根目录正式 Compose 收窄得到的可审阅候选，固定已验镜像、UID/GID、相对数据卷、文件 secrets 与两条 overlay 监听。它不包含 build 或自动拉取。运行前重新核对两条 overlay IP 与 Ali0 来源 IP，不能把本机仿真通过当成 NAS 原机实测。`deployment.env.example` 仅含非秘密 Origin，实际文件由部署渠道建立，不自动读取当前本机配置。

离线发布包在本机 `/tmp/anitrace-0.1.0-c17bba4-amd64.tar`，未进入 Git、未上传；临时目录不是长期归档，发布前核对 SHA-256，缺失则从已验镜像重新 `docker save`，重新记录包摘要。包中仅有 Docker allowlist 的应用与静态产物，没有凭据、数据库或验收 fixture。

## 应用前还需要什么

- 域名已确认，执行前核对相应 DNS／Caddy 与 NAS 首次发布的具体差异；没有新开公网端口的计划。
- 用户选择使用现有秘密文件，仍须给出管理员密码哈希与 Bangumi token 的实际主机和绝对路径。目标是服务目录 `secrets/admin-password-hash` 和 `secrets/bangumi-access-token`，文件 0600、目录 0700；只允许部署程序使用明确指定的文件，不寻找或打印秘密，不使用合成密码。若哈希尚不存在，再通过安全交互终端处理；不要在聊天中发送 token。
- 按 Homelab `AGENTS.md` 将最终配置先纳入 `hosts/home/anitrace/`，同步服务总表、Caddy、Glance、schedule、migration 与 changelog；核对备份覆盖，执行 `scripts/doc-check.sh` 和 `scripts/deploy.sh` diff。当前没有改 Homelab 仓库或远端。
- 从 Ali0 核对两条 overlay 实际可达、DNS 与证书；本机端口探测不能证明公网隔离。服务目录存在或配置漂移时保留现场，重新评估，不覆盖。

## 发布窗口与验收

通过受控渠道传输并核对离线包后，NAS `docker load`；核对加载后的 image ID 与 manifest 相同。新目录建空 `data`，按运行 UID 设置权限，单实例启动；不能使用 demo 或开发服务器。先从 Ali0 检查 health，再加入最终站点并 validate／reload Caddy；DNS 尚未配置时按授权新增。

正式 HTTPS 下验证登录、Secure/HttpOnly/SameSite Cookie、跨 Origin 拒绝、未登录业务／导出／文档隔离，错误 Bearer 拒绝；用户身份匹配后完成只读收藏同步、搜索与详情。重启后核对持久化、SIGTERM 和日志脱敏；对实际正式库做一致性备份与**另一个目录**恢复，检查记录／来源保真、旧 session 撤销和恢复零远端写入。上线后在发布窗口内观察错误与 health；不安排隐式持续监控。

Bangumi 真实写入另须指定测试条目、目标状态及是否恢复原状态；测试前后比较个人评分／标签／隐私／评论，集状态修改单独指定章节。没有这些输入时保持 `not_run`，不拿 fake 的 A05 替代。Emby 对象链接、Webhook 与实际播放器观察独立报告，不阻塞无 Emby 核心。

## 回滚与数据保护

首次发布若启动、鉴权、Origin、迁移或核心读取失败，停止新服务、撤回本次 Caddy 站点，保留整个服务目录及诊断，不删库。NAS 本轮没有旧 AniTrace 服务，因此不存在可以声称已验证的生产旧版本切回。

后续升级先停止单实例并保留旧镜像、配置和 SQLite backup／manifest。新版入口先备份再迁移；容器已实测 `0004`→`0008` 备份升级及未知 revision 拒绝启动。代码回退不代表数据库可降级；升级后写入的数据先保留，优先前向修复。确需恢复旧备份时，先核对将丢失的新增资料并获明确同意，再在隔离目录恢复和核对后切换；保留原库。
