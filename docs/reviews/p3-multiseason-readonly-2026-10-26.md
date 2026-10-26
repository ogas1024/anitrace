# 多季、分部与特别篇真实只读联调

日期：2026-10-26。用户指定《进击的巨人》与 TMDB 第 0 季页面，授权 Bangumi/AniTrace/TMDB/真实 Emby 联调。起点 `93ddede`，分支 `codex/emby-real-readonly-fixes`。同一 Agent 执行与自审，没有独立审查。

## 产品语义与来源

用户再次明确：日常条目信息主要看 Bangumi，几乎不打开 TMDB；Emby 则按 TMDB 刮削。AniTrace 继续以 Bangumi 动画条目作为作品/元数据/观看状态的主身份，TMDB 仅连接 Emby 的系列、季及集范围。同一个 TMDB 季可以对应多个独立 Bangumi 分部；不能因此合并作品或收藏状态。

公开 TMDB [季列表](https://www.themoviedb.org/tv/1429/seasons)、[第 3 季](https://www.themoviedb.org/tv/1429/season/3)、[第 4 季](https://www.themoviedb.org/tv/1429/season/4) 与 [第 0 季](https://www.themoviedb.org/tv/1429/season/0) 经浏览器实际读取。第三季 E12/E13 分界为“夺还作战前夜”/“初始的街道”；最终季 E16/E17 为“天地”/“断罪”。完结篇两部长篇列在 S00E36/E37，不在 S04 的 28 集内。

官方 Bangumi subject 与 `/v0/episodes` 的 type=0 公开主篇列表交叉核对标题、集数、首尾和日期；只读这些公开元数据，不读写用户逐集进度。第二季起 episode 的 sort 可延续全系列序号，subject 的 total_episodes 也可能包含附加内容；不能把它们直接当 Emby 季内集号。[官方端点定义](https://github.com/bangumi/api/blob/master/open-api/v0.yaml)

以下映射经过本例逐项核对，只用于临时验收。没有硬编码进产品、自动确认其它作品、建立第三方映射库或新增 TMDB API 凭据。

## 真实结果

真实 Emby 返回同一 TV series TMDB=1429 的 S01/S02/S03/S04，分别有 25/12/22/28 条带编号的实际媒体描述；S00 仅返回 E01–08 共 8 条。这里验证实际媒体元数据，不验证播放与文件内容。

| Bangumi 条目 | 经核对的 TMDB / Emby 范围 | AniTrace 真实观察 |
|---|---|---|
| [进击的巨人](https://bgm.tv/subject/55770) | S01E01–25 | present |
| [第二季](https://bgm.tv/subject/118335) | S02E01–12 | present |
| [第三季](https://bgm.tv/subject/217300) | S03E01–12 | present |
| [第三季 Part.2](https://bgm.tv/subject/263750) | S03E13–22 | present |
| [最终季](https://bgm.tv/subject/285666) | S04E01–16 | present |
| [最终季 Part.2](https://bgm.tv/subject/331752) | S04E17–28 | present |
| [完结篇 前篇](https://bgm.tv/subject/376739) | S00E36 | absent |
| [完结篇 后篇](https://bgm.tv/subject/415779) | S00E37 | absent |
| [OAD](https://bgm.tv/subject/80993) | S00E07 + E13–14，两个不连续目标 | present，仅检出 E07，不是齐全 |
| [无悔的选择 OAD](https://bgm.tv/subject/110049) | S00E15–16 | absent |
| [LOST GIRLS](https://bgm.tv/subject/221781) | S00E17–19 | absent |

11 个独立作品、12 个绑定，合计 7 present / 4 absent。即使同一系列/特别篇季有实际媒体，指定范围外的集也不能证明目标已入库。OAD 的两个绑定分别得到 present 与 absent，按既有任一实际媒体契约聚合为 present；当前没有实现全集完整度，不能据此声称三集均存在。此观察仅针对本轮允许库及其编号元数据，不推断文件在服务器其它位置的情况。

## 正式 API 链路

独立临时生产身份 SQLite，合成本地认证，真实后端 Bangumi/Emby provider：

1. 正式 `/search` 请求 limit=24，收到 total=22、22 个结果；后端两次官方只读搜索正确拼接，而不是把搜索失败解释为空结果。
2. 按 11 个 Bangumi ID 读取 work，标题保留 Bangumi 中文名，均读到完整简介；本地 UUID 各自独立。
3. 将经核对的具体季/范围写入临时绑定；后端验证服务器、库范围、SeriesId、TMDB 和季号。直接拿 Series 冒充 Season 返回 422，原有效绑定保留。
4. 正式 Emby 同步返回 202，Operation 终态 succeeded；逐一重读 work，断言上表状态、绑定数及 TMDB=1429；外链正确落在具体季。

该轮共 285 个外部 GET、2 个官方 `/v0/search/subjects` 只读 POST；先前发现与公开元数据核对不计入该数字。出站守卫只允许既有 provider 主机/协议的 GET，以及 Bangumi 该搜索 POST。零收藏写入、零 Emby 写入；本地绑定 PUT 与触发只读同步 POST 不等于远端写入。没有已核对的 Emby 浏览器模板，真实对象跳转仍未验。

## 修复与回归

- 真实 Bangumi 搜索即使请求 limit=50，响应也只返回 limit=20。原来严格要求回传 limit 与请求相等，会把正常响应判为上游失败。现在每次最多请求 20，在一次 15 秒预算内按实际收到的数量推进 offset，拼出本地最多 50 的请求页；保留 total，拒绝重复、错位、总量变化及提前空页，不切换镜像/旧接口。
- 搜索返回 short_summary，不能等同完整 subject。原来搜索缓存会推进完整详情时间，导致从搜索进入详情仍是空简介。现在不将搜索标为完整缓存，打开详情仍按需读 subject，已有完整简介保留。
- 新增 5 项 provider 分页回归与 1 项搜索→完整详情回归，均先复现原失败后修复。自动化继续使用合成数据与 MockTransport，禁止真实 HTTP；没有复制私人响应。
- 后端完整 `UV_CACHE_DIR=/tmp/anitrace-uv-cache uv run --directory backend --frozen pytest -q`：**258 passed**，保留既有 Starlette TestClient/httpx 弃用警告。未改前端、依赖、数据库结构或公开 DTO，未重跑前端测试/构建。
- 文档 Schema/本地链接及 `git diff --check` 通过。没有执行独立审查、额外 lint、依赖审计或 CI。

## 数据边界

没有修改现用正式/demo 库、用户收藏状态、Emby 媒体/播放/扫描、115、NAS、Caddy 或代理配置。临时绑定不是替用户永久确认作品关系；当前真实在看仍只有先前验证的一条，没有把本例 11 个作品加入收藏。

凭据仅在后端消费既有显式配置引用；报告不含账号、服务器/媒体 Item ID、媒体库名称、媒体路径、播放 URL、认证头或原始私人响应。TMDB/Bangumi 链接是无凭据公开条目地址。未执行部署、远端 PR 或 push。
