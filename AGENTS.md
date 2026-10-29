# AniTrace：Agent 工作入口

用中文交流，代码和标识符用英文。用户决定实现什么功能，Agent 负责调查、实现、验证、文档与完整 GitHub 交付，不把常规工程步骤交回用户。

## 每轮开始

1. 读 [当前状态](docs/STATUS.md)、[维护流程](CONTRIBUTING.md)；检查 Git 状态、差异、当前分支与已有工作。
2. 从 [文档地图](docs/README.md) 只读本任务相关契约与代码。首次接手加读 [产品](docs/product/overview.md)；修改工作方式时读 [开发规范](docs/maintainers/development.md) 和 [Git 工作流](docs/maintainers/git.md)。
3. 以用户本轮目标／明确选择的 Issue 确定范围；非平凡任务写简短验收目标，再执行。记录、[整理／编排](docs/maintainers/github.md#从原话到可实施的-issue)、实施分别按用户意图处理；整理保留原话、明确建议验收和依赖，等待用户按意愿／额度选择实施。不按历史编号、推荐顺序、标签或看板自动开工。
   看板同步是对应步骤的完成条件：整理并同步后，可选择的 Issue 放 Ready；选定并开工的 Issue 在实施前放 Doing 并回读确认。本地完成但待 PR／验收仍留 Doing；受权限限制或用户要求不写远端时明确报告未同步，详见 [状态同步](docs/maintainers/github.md#状态同步是执行步骤)。
4. 默认顺序工作；多 Agent 须有明确授权。不要搜索、恢复或复用 `.recovery/`。

## 不可漏掉的产品与工程边界

- 核心是个人 Bangumi 前端，媒体联动是辅助；观看记录在没有 Emby 时也能通过页面完整使用。不加社交、播放器、下载器或通用编排平台。
- 全层允许重构，包括产品语义、UI、技术栈、身份、API、数据库和导出格式。新需求可以改变旧契约和测试；同时说明资料保留、转换和恢复，不静默丢数据，不以旧实现拒绝新需求。
- TypeScript/React/Vite + pnpm；Python/FastAPI + uv；SQLite/SQLAlchemy/Alembic。当前一个部署单元、一个后端进程。技术基线是默认选择，不是永久限制。
- UI 先读 [共享控件、图标与动效](docs/reference/ui.md#8-共享控件与图标2026-10-27)：shadcn/ui + Tailwind v4，共享业务控件、Icon.tsx/Lucide，保留用户指定的四个导航图形；Motion 尊重 reduced-motion。UI 修改必须查看实际渲染，动效另验。
- 正式业务使用 session/CSRF 或独立 Agent Bearer；demo 与正式数据库、入口隔离。失败不能返回伪成功、空结果或 demo 数据。带凭据的外部请求只经后端。
- Bangumi 只用官方公开 `/v0` 与开发者 UA，收藏分页最多 50；条目修改只发送 `type`，不回写评分、标签、评论、隐私。集状态走专用接口；二刷不清空已看集。结果不明只读确认，禁止盲目重发与离线写入队列。
- 同步失败保留缓存；Emby 未知／未关联／过期不算未入库。官网同步不推断观看日期，整部完成由用户确认；可信 Emby 集完成可按契约记账，不自动完成整部。
- 来源读取按 [资源契约](docs/reference/resource-tags.md)：已支持站点单页读取，不跟重定向、不批量爬取；未知站点允许粘贴。解析只给草稿建议，保存不联网、不重解析、不覆盖人工修正，仅替换当前来源。
- 不用删测试、放宽断言、关闭类型检查制造通过。按 [验证规范](docs/maintainers/verification.md) 选择相关检查；自审与独立审查、fake 与真实联调分别记录。

## 操作权限

- 用户选定功能／Issue 即默认授权完整源码交付：主题分支、按需 worktree、实现与验证、精确暂存和签名提交、推送、PR、跟进 CI／审查、合并、同步本地 main、回填结果、关闭满足验收的 Issue 和回读 Done。不要在 push、PR 或合并前逐步询问；用户明确要求只做本地或暂不合并时才收窄范围。
- Agent 按 [风险与交付批次](docs/maintainers/git.md#按风险选择交付批次)判断是否立即交付：微小低风险改动先必要验证和签名提交，可与同主题的已选工作攒批，共用 PR／CI；完整功能、跨层／高风险或需及时生效的修复及时独立交付。待批提交须可追踪、说明合批时机并留 Doing，不自动扩展到未选功能。
- 共享 `main` 走 PR，保持 CI 与验收门槛。发布／部署按所选任务的上线目标和 [发布流程](docs/maintainers/releases.md)推进；真实服务写入、丢弃已有工作、删除未保留资料和改写共享历史仍按具体范围执行，不因常规交付授权静默扩大。
- 不读取或输出 `.env`、token、SSH/age 私钥，不寻找已有服务凭据。本地测试使用合成数据／fake provider，真实 Bangumi／Emby／115／NAS／Caddy／DNS 操作另核对范围。
- Homelab 配置属于独立仓库；涉及部署先读其 AGENTS，不把此仓库的示例当作修改授权。不修改全局 Dotfiles 或全局 Agent 约定。
- 不直接删除用户数据；恢复先备份。签名失败先确认 Bitwarden 运行且解锁，不生成私钥、不关闭签名。Shell 脚本使用 bash + `set -euo pipefail`，执行 ShellCheck。

## 结束时

相关验证通过才标完成。形成交付批次后按 [任务类型与结束条件](docs/maintainers/github.md#issue-的完成与上线)继续完成 PR／CI／合并、Issue 关闭与 Done 回读；调查按其结论交付独立结束。微小改动决定攒批时明确提交、检查、原因与交付时机；用户限制范围或存在实际阻碍时准确报告，不将待批／未验收项标 Done。同步受影响的唯一文档；仅当能力、发布、限制或接手位置变化时更新 [STATUS](docs/STATUS.md)，不追加每轮流水账。短任务证据放提交／PR；跨会话大任务使用 [计划模板](docs/maintainers/templates/work-plan.md)。交付分别说明本地结果、检查、真实联调、部署和 Git 状态；未做的如实说明。
