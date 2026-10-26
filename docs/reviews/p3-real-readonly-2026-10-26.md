# 真实在看与 Emby 单条目只读联调

日期：2026-10-26，最终链路完成于 15:04（Asia/Singapore）。用户明确要求使用当前真实 Bangumi 在看与 Emby 测试，预期只有一条。起点 `2ab3269`；分支 `codex/emby-real-readonly-fixes`。本文为同一 Agent 的执行与自审记录，没有独立审查。

## 结果

- 官方身份读取与带 `subject_type=2,type=3` 的收藏列表成功，当前在看确实只有 1 条；用户看到的结果为《尼古喵喵》。不把当前筛选扫描记作新一次全量收藏同步。
- 真实 Emby 身份核对成功，可读逻辑媒体库 3 个；找到同名 Series，确认第 1 季及所属 TV series TMDB 身份。完整读取该季返回 12 条带编号的实际媒体描述，0 个已知虚拟项、0 个无法判定项。这里检查媒体元数据，不验证能否播放。
- 新建独立临时生产身份库，使用合成 AniTrace 认证及真实后端 provider，正式 REST 完成：按 Bangumi ID 定位 200 → 候选 200 → 具体季 200 → 临时绑定 200 → Emby 同步 202 → Operation succeeded → 重读 work 为 `present, stale=false`。
- 收藏 `media=present` 筛选后的 total=1；`media=absent` total=0。TMDB 链接生成 TV series 的第 1 季页面；没有已核对的 Emby 浏览器对象模板，`links.emby=[]`，没有伪造跳转。
- 最终这一轮正式 API 验收向外部服务发送 51 个 GET；出站请求钩子拒绝其它方法、目标主机或协议。没有任何 Bangumi/Emby 写请求，也未访问播放、流媒体、扫描或媒体文件。

最初 Bangumi 在收到 HTTP 响应前发生 TLS 超时。无凭据官方端点诊断确认当前网络路径不可用；用户更换节点后原 TUN 配置恢复。未修改网络配置，未将失败解读为空收藏。

## 真实响应揭示的缺陷与修复

### 逻辑库与物理祖先不同

`Library/MediaFolders` 返回 CollectionFolder 的逻辑库 ID，而 `Items/{id}/Ancestors` 返回物理 Folder/AggregateFolder；即使目标来自该逻辑库的限定查询，两组 ID 也可能不相交。原实现因此错误返回 TARGET_UNREADABLE。

修复保留祖先交集的快捷校验；不相交时，对允许库逐一使用 `ParentId` 限定、类型和名称查询，再核对**精确 Item ID**，不使用同名作为范围证明。季通过已验证 SeriesId 与该系列的季列表核对，不把物理 ParentId 当作逻辑 SeriesId。不跟随循环的 Season 身份引用，不取消库白名单，不读取文件路径建立关联。

`ParentId` 限定搜索范围及附加字段的依据见 [官方 Items 查询](https://dev.emby.media/reference/RestAPI/ItemsService/getItems.html)，祖先接口语义见 [官方 Ancestors](https://dev.emby.media/reference/RestAPI/LibraryService/getItemsByIdAncestors.html)。

### 精简 DTO 缺少旧 LocationType

真实集列表含 Type、SeasonId、SeriesId 和编号，却没有 LocationType/IsVirtualItem。原实现据此只能给 unknown。显式请求 MediaSources 后，该目标 12 集都有 Default + Http + 有效 ID 的媒体描述。

现在只对目标详情/集读取额外请求 MediaSources，内部 DTO 仅保留 Type/Id/Protocol/ItemId。存在可信 Default 描述且对象身份一致时可记 present；全为 Placeholder 视为虚拟；Grouping、空/不完整、未知协议或不一致 ItemId 保持 unknown。显式虚拟标记优先。媒体 Path、DirectStreamUrl、RequiredHttpHeaders 等字段在转换时丢弃，不进入业务 DTO、数据库、日志或浏览器，也不访问这些地址。[官方媒体描述与枚举](https://dev.emby.media/reference/RestAPI/ItemsService/getItems.html)

## 回归与证据

`backend/tests/test_emby_real_shapes.py` 使用合成名称、ID 和 URL，仅复现观察到的字段形状，没有复制私人响应：

- 修复前：逻辑库候选可读但具体季接口 502；无旧 LocationType 的 Default 描述返回 unknown。新测试先得到对应失败。
- 修复后：完整候选→绑定→观察链路通过；物理 ParentId 与逻辑 SeriesId 不同仍能正确关联；同名但在白名单外的精确 Item ID 被拒绝，旧绑定保留。
- 覆盖 File/Http、Placeholder、Grouping、未知协议、缺 ID、不同 ItemId、空描述、显式 Virtual 优先、私密路径/请求头不进入内部 DTO，以及 Season 引用循环。
- 原测试曾假定 ParentId 必须等于 SeriesId；真实响应证明该假定不成立。改为验证 SeriesId 指向的必须是 Series，并增加上述正/负向用例；没有关闭检查或放宽库范围。

后端：`UV_CACHE_DIR=/tmp/anitrace-uv-cache uv run --directory backend --frozen pytest -q --tb=short`，**252 passed**，保留既有 Starlette TestClient/httpx 弃用警告。自动化测试继续阻止真实 HTTP；真实只读程序单独执行。前端、公开业务 DTO 与数据库结构没有变化，未重复前端测试/构建；历史 P3 的 25 项与视觉验收不是本轮重跑结果。

文档链接/Schema 与 `git diff --check` 通过。没有执行独立 lint、依赖审计或 CI，不将本地通过写成 CI 结果。

## 数据与未验证范围

- 现用正式/demo 数据库未迁移、未写入。测试关系和观察仅写入新建的私有临时库，不是替用户永久确认作品关系，也没有开启 Bangumi 写入基线。
- 真实凭据仅由后端读取既有显式配置引用；未输出或复制到仓库。报告不含账号、服务器/媒体 Item ID、媒体库名称、路径、媒体 URL、认证头或原始响应。
- 真实 Emby 浏览器路由/跳转、其它作品与所有实际库形态、真实 Bangumi 状态写入、播放能力、Emby/115 修改、NAS/Caddy、部署与远端 push 均未执行。本结果不能替代 P4/P5 或整库验收。
