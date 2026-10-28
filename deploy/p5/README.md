# P5 正式发布与配置快照

2026-10-28 已发布到 **https://anitrace.ogas.work**。本目录保存部署时的非秘密配置快照，权威源是 Homelab 的 `codex/anitrace-release`，提交 `45edb66`；[逐项验收](../../docs/reviews/p5-release-acceptance-2026-10-28.md)与[脱敏汇总](../../docs/reviews/p5-evidence/summary.json)记录本地／真实只读／部署范围。

| 项目 | 实际值 |
|---|---|
| 运行代码／数据库 | `c17bba4`／`0008_emby_watching`；本轮未改生产应用 |
| NAS | Home，原生 amd64，`/vol1/1000/Dockers/anitrace`，运行 UID/GID `1000:1001` |
| 镜像 | `anitrace:0.1.0-c17bba4-amd64`；image ID／离线 tar SHA-256 见 [manifest](manifest.json)，NAS 加载后逐值核对 |
| HTTPS | Ali0 Caddy 的既有 `home` 宏，两条 overlay 访问 NAS 18080；现有 DNS 解析已可用，本轮未改 DNS 或新增公网端口 |
| 认证 | 管理员 `admin`；用户授权随机初始密码，明文仅存发布机 0600 私有文件，NAS 仅部署哈希；不进 Git／镜像／日志 |
| Bangumi | 使用用户指定的本机 token 文件，由 SSH 程序供应；NAS secrets 目录 0700、文件 0600，内容不显示 |
| 出站 | NAS 直连公开接口失败，LAN 代理实测 200；经用户单独批准，Bangumi provider 使用 Mac mini `10.1.1.20:7890`，HTTPS 校验保持开启 |
| 同步 | 完整身份／基线核对后启用启动及每 900 秒只读同步；真实收藏／章节写操作为 0 |
| 可选功能 | Emby／Webhook／Agent 尚未在基础配置启用，无 Emby 核心可正常使用 |

[compose.yaml](compose.yaml) 固定正式镜像、非 root／只读根／单 worker、相对 data 卷、文件 secrets 与两条私有监听；没有 build／自动 pull。`deployment.env.example` 仅保留 Origin 示例，实际 Compose 已固定用户确认的 Origin，不依赖该示例文件。`Caddyfile.snippet` 已经加入实际站点；Glance 书签已更新。三个服务的受管理配置经脱敏 diff 核对一致。

本目录保留 P5 首次发布时的配置与证据快照。后续 Emby 正式接入已由 Homelab `codex/anitrace-emby` 管理，当前使用／手动步骤见[Emby 指南](../../docs/23-emby-setup.md)；不要把此首发快照的「未启用 Emby」当成当前状态。

## 已通过的实际发布检查

- 公网 HTTPS health、未登录业务／导出／OpenAPI 401、错误 Bearer 401；正式登录 Cookie 的 Secure／HttpOnly／SameSite、无 CSRF／跨 Origin 403、退出撤销。
- 真实只读同步完成，583 个作品快照、在看 1 部；v2 导出与原机重启后的作品／历史／偏好相等，正常重启保留会话；优雅退出日志已观察。
- 正式 Chrome 1440／390／320px 登录／设置／真实收藏／详情／历史／退出通过，页面业务修改 0；稳定截图已查看，私人截图只在本机私有临时目录，不入仓库。
- 正式库一致性备份 `data/backups/p5-after-sync-20261028.sqlite3` 与 `.manifest.json`，恢复到另一个文件 `data/p5-after-sync-isolated-20261028.sqlite3`：583 个作品及所有业务导出语义相等，完整性／外键通过，恢复后会话表为空，上游请求 0。
- Home 既有备份扫描覆盖 `.sqlite3`，excludes 不排除 AniTrace；未等待下一次异机 restic 快照，不声称异机已收到新服务备份。没有新增定时任务。

## 改密、升级和回滚

当前改密通过安全交互终端调用镜像的 `python -m app.cli hash-password --output <新文件>`，不覆盖旧 hash。通过配置渠道切换后重建容器，所有旧会话失效；设置页暂无改密入口。

后续升级先停单实例，保留旧镜像、配置、SQLite backup／manifest。入口先备份再迁移；本轮实测旧 P4→0008 保真升级与未知 revision 拒绝启动。恢复只能写新文件并隔离核对，不能覆盖现用唯一副本。代码回退不代表数据库可 downgrade；如会丢失升级后的新资料，先明确范围再恢复。

首次发布若核心启动／认证／读取异常，停新服务、撤回新增 Caddy 站点并保留整个 data 与诊断。尚无旧生产 AniTrace 版本可以声称已验切回。Mac 代理离线会影响 Bangumi 新同步，已缓存收藏和本地历史继续保留。

真实 BGM 收藏／章节写入仍须指定对象和状态／恢复范围；Emby 对象链接、Webhook、播放器观察另做。CI、Python／基础镜像漏洞扫描未执行。当前只完成本地签名提交与部署，没有 push／PR／镜像仓库发布。
