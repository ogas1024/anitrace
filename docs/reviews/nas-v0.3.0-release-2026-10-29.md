# v0.3.0 NAS 上线与完整自动关联回验

2026-10-29，纠正用户指出的收藏驱动与手动分批问题；[#9](https://github.com/ogas1024/AniTrace/issues/9)。[PR #31](https://github.com/ogas1024/AniTrace/pull/31) 已通过当前提交 CI 并合入；[实现与规模验收](emby-library-linking-2026-10-29.md)、[部署机器回执](nas-v0.3.0-deployment-2026-10-29.json) 分别保留离线、临时真实副本和生产证据。当前 Agent 自审，无独立审查。

## 发布与切换

[v0.3.0](https://github.com/ogas1024/AniTrace/releases/tag/v0.3.0)，实际运行源码 `efa52a33ee58590b02cc8f474dbdf9cc8b6552ea`。[发布40878085769](https://github.com/ogas1024/AniTrace/actions/runs/40878085769) 源码、双原生架构及各自同摘要容器验收全部通过；[转运40879879019](https://github.com/ogas1024/AniTrace/actions/runs/40879879019) 只导出既有已验 amd64 镜像，无重新构建。

- 总摘要 `sha256:d41bf37faeb47f5690125a4cb25b09f73a345db8a5a4c4f8fae291ee6b5a8f62`。
- 已验 amd64 摘要 `sha256:27a56e3305dd6232b4b5d1a5be7bc421803a46c3732015ccc9e9c84b2ff3786f`。
- NAS image ID `sha256:68fe1c96b27bb80e26d4b62984da9d80ddd6c553865c34a1cf109512f8df0c5d`，版本、revision、架构与回执一致；包SHA-256见机器回执。

Homelab干净隔离分支 `release/anitrace-030` 以签名提交 `1573bba` / `5dd29bb` 保存目标配置与结果，主目录无关改动未动；管理工具只变更镜像和开发者UA，远端配置备份 `.deploy-backup/20261029-211538`。旧v0.2.0镜像保留，数据库0008/export v2无结构迁移。

预备备份在新镜像无网络容器中恢复：615作品/4绑定、全部导出资料相等、完整性和外键通过、恢复session撤销。第一次只读挂载因WAL共享内存文件缺失不能打开；将已完成的一致性备份及manifest复制到隔离可写目录后通过，原备份未改动。13:15:55 UTC切换前停旧实例再做最终备份 `data/backups/pre-030-final-20261029.sqlite3`及manifest，SHA-256 `3d7febf63c1d2b7c333f294577431f35b73e943c4d8b89b98ef1ab79a87c9ca4`。恢复不得用旧备份覆盖上线后资料，同结构回退优先保留当前库只切旧镜像。

## 实际完整扫描

正式HTTPS既有session可用，新入口实际渲染。点击一次“扫描媒体库并自动关联”，刷新页面再展开时仍在运行；无下一批，重复启动按钮禁用。生产任务13:16:39至13:18:28 UTC自行完成，约110秒：

- 扫描243个Emby电影/系列，涉及136个已收藏候选；86条自动保存，34项需确认，16项 `INCONSISTENT_SCAN` 明确保留未关联。
- 《龙与虎》真实生产关系为S01 E01–E25；自动结果带入库观察，无需额外点击刷新。
- 正式页面显示完整结果与重新扫描入口；歧义只需按需核对，不能将16项读取失败算作未入库或全部自动成功。

上线前、扫描后均比对最终备份：615作品收藏状态/存在性、来源、历史、展示偏好保留；原4条绑定逐值一致，新增86条后共90条。三个观看开关逐值保持原设置，没有新增启用、导入历史或建立章节映射。完整性ok，外键0违例。HTTPShealth200、未登录业务401；扫描后容器healthy，启动以来ERROR/Traceback/Unhandled计数0。

实际保存的是本功能授权的本地媒体关系。远端仅元数据GET，没有写Bangumi收藏/章节或Emby已播；未修改凭据、代理、DNS、通知或无关基础设施。本批结束，不自动开始未选Issue。
