# AniTrace 持续迭代与协作手册（人 × Agent）

> 本手册是面向项目主理人（你）的**端到端实战操作指南**：记录从「日常使用发现问题」到「Agent 编排开发、合并发版、Ten0 自动更新与应急恢复」的完整闭环。
> 它本身也是一份**持续演进的活文档**——实战中摸索出更省额度、更顺手的做法时，随时修订本文档并同步更新 `.agents/skills/` 中对应的 Skill。

---

## 全流程总览

```mermaid
flowchart LR
    Use["1. 日常使用 AniTrace<br/>发现 Bug / 痛点 / 重构想法"]
    FB["2. feedback（不动代码）<br/>查代码核实 + 批判性讨论<br/>去重 / 标依赖 / 标 pinned"]
    Pool["GitHub Issues 池<br/>唯一跨会话记忆"]
    Go["3. 你决定何时开工<br/>（看看积压 / 开工 / 迭代）"]
    IT["4. iterate（1 会话 = 1 批次 PR）<br/>自动排优装箱 → 编码 + 同步文档<br/>mise run check → PR → CI 合并"]
    Tag["5. 自动打 Tag（vX.Y.Z）<br/>纯文档跳过 · 需改 Ten0 暂缓"]
    GHCR["GitHub Actions<br/>构建并推送双架构 GHCR :latest<br/>+ GitHub Release"]
    VPS["6. Ten0 自动拉取更新<br/>update.sh + /api/v1/health 校验<br/>失败自动回滚 + 启动前自动备份迁移"]

    Use --> FB --> Pool --> Go --> IT --> Tag --> GHCR --> VPS --> Use
    Pool -.大型多会话重构 / 新里程碑.-> Plan["docs/plan.md + run-plan<br/>按 DAG 逐切片推进"] -.-> Tag
```

---

## 1. 你的职责与常用口令速查

你的日常只聚焦两件事：**① 真实使用并反馈**；**② 决定什么时候花额度开工（及偶尔把最难受的项置顶）**。其余去重、排依赖、划批次、写测试、盯 CI、合并发版全部交由 Agent 完成。

| 你想做什么 | 建议会话方式 | 直接这样说 | 对应 Skill | 是否改代码 / 发版 |
|---|---|---|---|---|
| 随时汇报 Bug、UI 瑕疵、功能想法或重构念头 | 随时聊（1 条或攒多条一起丢） | 直接描述 + 贴红框截图，或说「记录一下这几个反馈」 | [`feedback`](../.agents/skills/feedback/SKILL.md) | **不改代码**，对齐后自动建/并 GitHub Issue |
| 某条问题看着特别难受，想插队优先修 | 在 `feedback` 或开工时顺口提 | 「这个很影响体验，优先修 / 置顶」 | `feedback` / `iterate` | 给 Issue 挂 `pinned` 标签，排期自动置顶 |
| 先看一眼当前积压了啥、下一批打算做什么 | 新开会话 | 「看看积压」 / 「下一步打算做什么」 | [`iterate`](../.agents/skills/iterate/SKILL.md) | **不改代码**，只输出排优队列与建议批次 |
| 额度合适，正式启动一轮持续改进 | **建议新开会话**（省上下文额度） | 「开工」 / 「迭代」 / 「修一批」（可附「这次只做轻量的」） | [`iterate`](../.agents/skills/iterate/SKILL.md) | 自动选批 → PR → CI 合并 → 按规则打 Tag |
| 额度充裕且快重置，想单窗口并行跑 2 批（默认 2，可指定 `/parallel 3`） | **新开 1 个会话** | 直接发 `/parallel`（或 `/parallel 3`） | [`parallel`](../.agents/skills/parallel/SKILL.md) | 主 Agent 统筹拆批 + 隔离分支 Subagent 并行开 PR → 串行合并 + **统一只打 1 次 Tag** |
| 额度充裕，想手开 2 个独立窗口各跑一批 | 新开 2 个会话 | 两个窗口各发 `/iterate` | [`iterate`](../.agents/skills/iterate/SKILL.md) | `in-progress` 防重 + `.worktrees/` 隔离，各自合并发版 |
| 推进跨多会话的大重构 / 新里程碑 | **新开会话** | 「按计划继续」 / 「做 `<切片ID>`」 | [`run-plan`](../.agents/skills/run-plan/SKILL.md) | 仅当 `docs/plan.md` 有活跃切片时执行 |
| 某次破坏性改动已按提示改完 Ten0 `.env`，通知发版 | 当前或新会话 | 「Ten0 准备好了，打 Tag 发布吧」 | `iterate` | 在 `main` 打正式 Tag 触发 GHCR 更新 |

> **省额度习惯**：`feedback`（讨论建单）与 `iterate`（动手施工）尽量分开会话。讨论留在 GitHub Issues 里，开工时新开干净会话，避免长对话每轮重复吞 Token。

---

## 2. 端到端完整实践步骤

### 步骤一：使用中发现问题 → 走 `feedback` 批判性整理

1. **怎么汇报最省排查轮次**：
   - 前端问题：直接发**圈出红框的截图 + 所在页面**；
   - 功能/体验不满：直接说**哪里不顺手、你期待什么**，不需要自己提前设计实现方案。
2. **Agent 会做什么**：
   - 先查代码核实现状（排除“其实已有但藏得深”或误解）；
   - **批判性讨论**：不盲从——如果想法破坏产品边界或把 UI 问题误判成数据结构问题，Agent 会直接反驳并给出替代方案；如果你的真实体验证明原设计不合理，Agent 也会被你说服；
   - 扫一遍现有 Open Issues，同根因直接合并补充、不重复建单，有先后关系的标上 `depends-on: #N`；
   - 与你对齐后落盘为带标准标签的 GitHub Issues：
     - **类型**：`bug` / `polish`（UI 或微交互打磨）/ `enhancement`（功能）/ `refactor`（结构重构）
     - **体量**：`size:S`（可打包）/ `size:M`（单 PR 聚焦）/ `size:L`（独立大改）
     - **区域**：`area:web` / `area:backend` / `area:ops`
     - **插队**：`pinned`（你点名优先）

### 步骤二：拍板开工 → 走 `iterate` 自主排优与交付

当你新开会话说 **「开工」** 或 **「迭代」** 后，Agent 按确定性规则自主决策“做什么、做多少”，你无需手动挑 Issue：

1. **自动排优顺序**：
   1. `P0` 阻断 Bug（影响正常使用或数据安全）；
   2. 你标了 `pinned` 的高痛点项（若它依赖前置 Issue，自动先拉入前置项并说明原因）；
   3. **高杠杆解锁项**（先做完能简化或作废后续多条小问题的改动）；
   4. **同区域最高体验性价比聚类**（例如把 3–6 个前端小打磨一次解决）。
2. **单会话批次边界（风险严格隔离，绝不混炒）**：
   - **紧急止血**：`1` 个阻断 Bug → 独立 PR；
   - **同区打磨包**：`3–6` 个同 `area:*` 的 `size:S` → **合并进 1 个 PR**，只付 1 次全量验证与 CI 成本；
   - **聚焦功能**：`1` 个 `size:M`（最多顺路捎带改到同一文件的 1–2 个极小修）→ 1 个 PR；
   - **结构重构**：严格 `1` 个 `size:L` / `refactor` 独立成 PR；若超出单会话体量，拆成多切片写入 `docs/plan.md` 改由 `run-plan` 逐块推进。
3. **自动交付闭环**：
   - 编码 + 补测试 + 同步受影响的 `docs/product/` 或 `docs/reference/`；
   - 跑 `mise run check`（后端 pytest + 前端 test/build + 文档与导出 Schema 校验 + shellcheck）；
   - 开 PR（自动关联 `Closes #N`）→ 盯全量 CI 绿灯 → Squash Merge → 同步清理本地 `main`、worktree 与 `in-progress` 标签。

### 并行迭代（额度充裕时可选，推荐默认并发 = 2）

平时单会话跑 `/iterate` 零额外心智负担；额度充裕、临近重置时，支持两种并行形态：

- **模式 A（推荐，单窗口 `/parallel` 总控 + 隔离 Subagent）**：
  - 平时零常驻上下文消耗（`disable-model-invocation: true`，仅在你手动输入 `/parallel` 时激活，默认并行 `2` 批，也可指定 `/parallel 3`）；
  - 主 Agent 一次性扫 Issue 挑出相关性低的批次 → 统一贴 `in-progress` 锁单并设置语义化中文标题 → 派发带独立分支工作区（`Workspace: "branch"`）的 Subagent 各自实现、过 `mise run check`、开 PR 并等 CI 绿灯；
  - Subagent 不碰合并与发版；总控按顺序逐个 squash-merge（若后一个 PR 需 rebase，直接 `send_message` 唤醒对应 Subagent 原地 rebase + 重跑 `mise run check`），最后统一摘标、清理全部临时分支工作区、**只打 1 次 Tag**。
- **模式 B（手开 2 个独立 `/iterate` 窗口）**：
  - 每个会话各自贴 `in-progress` + 留 2 行非约束性认领评论，并在 `.worktrees/<分支短名>/` 独立工作树里干活，主目录始终干净停在 `main`；
  - 第二个窗口自动避开已认领与高重叠任务，后合并的 PR 自动 `rebase` 自解冲突并动态递增 Tag。

### 步骤三：自动发版判定（零多余版本状态）

项目不维护 `-rc` 预发布通道或手写发布清单 JSON，永远只有清晰的正式版本 Tag（`v0.6.7`、`v0.7.0`……）。每次打 Tag 均由 [release.yml](../.github/workflows/release.yml) 自动构建多架构镜像（`linux/amd64`, `linux/arm64`）并更新 `ghcr.io/ogas1024/anitrace:latest` 与 GitHub Release：

- **自动打 Tag（默认）**：向后兼容的运行时改动（修 Bug / UI 打磨 / 常规功能 / 自动 Alembic 迁移）合并后，Agent 立刻打 Patch 或 Minor Tag 触发构建；
- **跳过打 Tag**：纯文档、Skill、CI 配置类 PR，不触碰运行时代码，不浪费构建；
- **暂缓打 Tag（极少数破坏性变更）**：若本次合并需要你先在 Ten0 上改 `.env` 或执行手工数据切换，Agent 合入 `main` 后先不打 Tag，明确告诉你 Ten0 要改哪一行，等你改完确认后再打 Tag 推 `:latest`。

### 步骤四：Ten0 自动跟进最新版（一次性配置）

保持「Ten0 主动拉取（Pull）」模式，不把服务器 SSH 密钥交给 GitHub，直接复用 Ten0 已配置好的 Docker 代理链路。

#### 首次在 Ten0 启用每 10 分钟自动更新（假设部署目录为 `/home/ogas/Services/anitrace`）

```bash
# 1. 将仓库中的 deploy/update.sh 复制到你的 Compose 目录并赋权
chmod +x ~/Services/anitrace/update.sh

# 2. 按实际部署目录与端口检查并安装 systemd 服务与定时器
#    （修改 service 文件中的 ANITRACE_DEPLOY_DIR、ANITRACE_HEALTH_URL 和 ExecStart）
sudo cp deploy/anitrace-update.service deploy/anitrace-update.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now anitrace-update.timer

# 3. 核对定时器已生效
systemctl list-timers anitrace-update.timer
```

#### 常用运维命令

```bash
# 不想等 10 分钟，发版构建完成后立即手动触发一次安全更新
sudo systemctl start anitrace-update.service

# 查看最近更新与健康检查日志
journalctl -u anitrace-update.service -n 50 --no-pager

# 临时暂停 / 恢复自动更新（做破坏性迁移准备前可用）
sudo systemctl stop anitrace-update.timer
sudo systemctl start anitrace-update.timer
```

`update.sh` 内部行为：先 `docker compose pull` 比对镜像 Digest（无新镜像零重启）→ 有新镜像才 `docker compose up -d` → 容器入口 `docker/entrypoint.sh` 自动执行启动前备份与 Alembic 迁移 → 30 秒内探测 `/api/v1/health` → **若不健康则自动重新打标并回滚至旧镜像**。

---

## 3. 应急回滚速查

### 情况 A：新版本启动异常（已被 `update.sh` 自动回滚）
1. 看失败原因：`journalctl -u anitrace-update.service -n 80 --no-pager`；
2. 暂停自动拉取避免 10 分钟后反复重试坏镜像：`sudo systemctl stop anitrace-update.timer`；
3. 把报错日志直接丢给 Agent 修复并发布新 Patch 版本后，再 `sudo systemctl start anitrace-update.timer`。

### 情况 B：新版本已跑起来，但线上行为或迁移有问题，需退回指定旧版本 + 旧库
```bash
cd ~/Services/anitrace
sudo systemctl stop anitrace-update.timer
sudo docker compose stop anitrace

# 若涉及数据库迁移回退，先留存当前库，再从 /data/backups/ 恢复最近一份迁移前快照
ls -lt ./data/backups/
cp ./data/anitrace.sqlite3 ./data/anitrace.sqlite3.broken.$(date +%Y%m%d-%H%M%S)
rm -f ./data/anitrace.sqlite3-wal ./data/anitrace.sqlite3-shm
cp ./data/backups/<迁移前快照>.sqlite3 ./data/anitrace.sqlite3

# 将 Compose 中的 image 临时改为上一个稳定 Tag（例如 :0.6.6）后拉起
sudo docker compose up -d anitrace
```

---

## 4. 实战磨合与约定迭代记录

- **2026-12-25（对齐 MarkHub 轻量化工作流）**：精简 `AGENTS.md` 为高信号入口，引入 `.agents/skills/`（`feedback` / `iterate` / `parallel` / `run-plan`）与 `.worktrees/` 并发隔离；退出 GitHub Projects 看板、每轮 `STATUS.md` 流水账和三段式发布清单（`.github/releases/*.json`、`latest.yml`、`transfer.yml`）；统一用 `mise run check` 本地校验、推 `vX.Y.Z` Tag 自动发版，以及 `deploy/update.sh` 自动拉取与失败回滚。
