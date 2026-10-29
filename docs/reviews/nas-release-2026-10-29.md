# v0.2.0 NAS 发布与上线回验

2026-10-29，用户授权“跑通整个流程，并确立工作流”；跟踪 [#27](https://github.com/ogas1024/AniTrace/issues/27)。原运行 c17bba4，当前运行 **v0.2.0 / 07e44af0fda9d52747353b8983bdf6a3520b6ea2**。当前 Agent 自审，没有独立审查。[部署机器回执](nas-v0.2.0-deployment-2026-10-29.json)保留运行身份与检查结果。

## 源码、发布与镜像

[PR #28](https://github.com/ogas1024/AniTrace/pull/28) 确立默认按批次上线与版本输入，当前 CI 通过后合并。发布[40865885410](https://github.com/ogas1024/AniTrace/actions/runs/40865885410) 源检查、两种原生架构、各自推送后同摘要容器验收及 manifest 均通过，[v0.2.0](https://github.com/ogas1024/AniTrace/releases/tag/v0.2.0) 已正式发布；原 v0.1.0 草稿保留。

- 总摘要：`sha256:8f88634b1eb0d9ec45d022577989bbd585385d40e5c4e006bbb1ca4f5ef671ff`。
- amd64 已验摘要：`sha256:055b085b3e64fb5eb069ce1743369f82136d40a92c862bfe0283f4b4c0e86d7f`。
- NAS 实际 image ID：`sha256:b9077e5ee520ca744888d9c94a65b97a870ec4120095fc290635e92bbf68827a`，源码、版本、架构逐值核对一致；Compose 固定该 ID、pull_policy never。

本机 gh 登录缺 read:packages，Docker 登录成功仍无法拉取。通过 [PR #29](https://github.com/ogas1024/AniTrace/pull/29) 补足受控转运；校验器及维护测试16项通过，PR当前CI通过合并。[转运40868104921](https://github.com/ogas1024/AniTrace/actions/runs/40868104921) 使用仓库内最小读取权限，将上述既有精确镜像导出为三天私有artifact，没有重建或向NAS供应registry凭据。包 SHA-256 `6c54c1d8fdc5bab5ab326f44709ca17beeb223b4c161baabfcbbbbec04443213`，下载校验及NAS加载后image ID一致。

## 资料保留、演练与切换

生产609作品、1条媒体绑定。预备一致性备份在新版同一image ID容器中以无网络、只读备份挂载恢复到私有临时库：全部导出业务资料相等，integrity ok、外键0违例、恢复session0、远端请求0；数据库仍0008/export v2，无结构迁移。

Homelab复用干净隔离工作树 `/private/tmp/anitrace-homelab-p5` 的 `release/anitrace-020`，主目录已有改动未动，目标配置与结果签名提交为 `4a6e1a1`／`d794061`。部署前受管理配置脱敏一致；改动仅镜像与开发者UA版本，使用管理脚本备份／下发。11:51 UTC 停旧实例后创建最终备份 `data/backups/pre-020-final-20261029.sqlite3`及manifest，SHA-256 `89d438cf88585bcbfb8950ddd75b4502b959664446c75ee7ec64644d49c23782`，再启动新版并等健康。旧镜像和配置恢复点 `.deploy-backup/20261029-195109` 均保留。

上线后与最终备份比较：609作品、原绑定、来源、收藏状态／存在性、历史、展示偏好全部保留，完整性ok、外键0。最初核对脚本误用旧记录假定三个观看开关关闭，实际备份已为true/true/true；已逐值比较完整偏好表，确认部署前后相同，没有擅自关闭或新增启用。此处更正发布准备说明的旧假设，不把三个开关为true当作通知兼容已验。

## 实际回验

- NAS 实际镜像及revision与上述版本一致，容器healthy；HTTPS health 200，未登录collections 401；启动日志汇总未见ERROR/Traceback/Unhandled。
- 既有浏览器session升级后可用，实际渲染设置、观看记录和真实《龙与虎》详情；Bangumi/Emby已连接，新增自动关联与简化观看辅助入口可见，25集与原看过状态正常。
- 使用当前部署镜像已安装的业务代码，现有显式Emby配置、公开Bangumi 909数据与仓库合成种子在新临时库执行实际自动关联API：S01 E01–E25唯一落定，S00六特别篇排除，重复执行无重复，刷新present，资源／收藏保留。Emby GET90、公开Bangumi GET3、远端写入0，见[机器报告](nas-v0.2.0-autolink-2026-10-29.json)。生产没有灌入该临时绑定或观看记录；升级后用户可从设置发起正常自动关联批次。
- 首次镜像内验收脚本因发布镜像未打包示例JSON而失败；显式内嵌同一仓库合成种子后通过，未改动已部署业务源码或伪造上游数据。

未执行真实Bangumi收藏／章节写入、播放通知兼容、Safari/iOS；没有修改DNS、代理或用户凭据，也没有建立后台Agent／定时部署。旧版同为0008，可按记录切回旧镜像并保留当前库；恢复备份前仍须保留之后的新资料。
