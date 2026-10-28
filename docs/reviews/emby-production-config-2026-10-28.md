# Emby 正式配置与只读验收

日期：2026-10-28。用户要求代为配置 Emby，并为需要手动操作的部分给出文档。AniTrace 起点 `51e60aa`／分支 `codex/emby-production-config`；Homelab 在既有隔离 worktree 从 `45edb66` 创建 `codex/anitrace-emby`。同一 Agent 顺序执行、自审，无独立审查。

## 结果与数据影响

**正式 Emby 基础连接与指定观看身份已配置，真实只读及正式页面通过。** [用户操作指南](../23-emby-setup.md)区分已完成接入、作品／章节人工关联和通知能力核对。真实自动采集、自动记账和 Bangumi 章节写回保持关闭；没有生成 Webhook secret 或改 Emby 通知配置。

- 使用用户上轮提及并本轮授权接入的现有 `secrets/emby-api-key`。先仅检查该确切路径存在，再由程序使用；未回显内容，没有搜索其他秘密。NAS `secrets/emby-api-key` 文件 0600，未进 Git／镜像。
- GET-only 发现服务器、当前 3 个逻辑库及唯一启用的 `ogas` 用户。身份与明确库范围由程序写入私有临时配置，再经 SSH 供应 NAS `.env.emby`（0600）；仓库只保存 `.env.emby.example` 的键名，不保存 ID 或原始私人响应。
- 正式变更前生成 `data/backups/before-emby-20261028.sqlite3` 与 manifest，版本 `0008_emby_watching`。仍使用首发同一个 image ID；没有生产应用、API、前端、依赖或数据库结构改动。
- Homelab `env_file` 提供身份／范围，环境只放内部 API 与 `_FILE` 路径，文件 secrets 只读挂载。Emby provider 使用 `trust_env=False` 直接访问 NAS，不经过已授权的 Bangumi LAN 代理。
- 配置先签名保存为 Homelab `f649584`，经 deploy.sh 脱敏 diff／secret 键检查／apply，再重建 AniTrace。只读扫描在启动后完成；没有猜测永久作品关联，也没有保存验收用绑定或章节映射。

## 实际检查

机器证据见[脱敏 JSON](emby-production-config-evidence-2026-10-28.json)。

| 检查 | 结果与范围 |
|---|---|
| 发布机发现 | passed；3 个受控 GET，仅服务器／库／用户列表；唯一启用 ogas，3 个库，远端写入 0 |
| NAS 原机连接 | passed；容器读取实际配置后，再用同样 3 个受控 GET 核对配置服务器／用户／库范围；通知秘密未配置 |
| 正式设置 | passed；Bangumi／Emby 已连接，观看身份 configured=true，webhook_configured=false，三个开关关闭 |
| 正式媒体页面 | passed；从已存在的在看作品进入关联面板，只读搜索《进击的巨人》TMDB 1429，进入系列并读取 5 个季候选；未选择添加或保存 |
| 布局 | passed；1440／390／320px，关联弹窗无横向溢出，页面运行错误 0；稳定设置和手机分季截图已查看，只留本机私有临时目录 |
| 资料保护 | passed；浏览器操作前后导出的历史、作品 UUID／绑定／来源语义相同；除登录／退出外业务修改 0，未触发播放或真实写回 |
| 部署约束 | passed；原机 healthy，既有配置漂移检查一致；Homelab 文档／差异检查通过，变更前正式库备份已生成 |

生产程序未变，本轮只做相应配置／文档和真实运行验证，没有重复 P5 无变化的 471／53 全套、镜像构建或迁移测试；此前计数仍属于 P5 日期与范围。没有把配置成功当成自动记录成功。

## 手动部分与限制

官方通知说明确认服务由插件提供，但官方 Webhooks 概述没有完整字段／请求头契约；已在[操作指南](../23-emby-setup.md)引用原始来源。用户如需继续自动记录，只需核对其 Emby 通知界面的插件版本、播放事件和自定义请求头能力；没有要求组织播放器矩阵或发送私人原始 payload。

没有经核实的 Emby 浏览器深链模板，因此保持留空。没有通知发送端样本／Webhook secret／真实播放观察，自动采集仍未启用；旧已看导入需要明确映射和人工确认，未代用户执行。真实 Emby／Bangumi 远端写入、播放、扫描、删除、通知配置变更均未做。

后续更换服务器／账号／库范围需重新核对，原有历史保留，采集开关会失效关闭。当前三个开关也可继续保持关闭，核心页面正常使用。若撤回此次接入，先保留新增期间资料，在 Homelab 去掉本轮 env_file／Emby 环境与 secret 引用，再经同样配置流程重建；不要删除 key、库或用户数据。

Git 按既有委托签名保存；AniTrace 本地整合结果见交付，Homelab 独立分支保留以保护原 main 其他未提交工作。未 push／PR，未修改 Caddy、DNS 或 Emby 容器配置。
