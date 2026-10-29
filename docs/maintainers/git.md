# Git 工作流

默认 **main + 按工作目的命名的短期分支 + 按需 worktree + PR**。main 是共享的可交付源码；线上运行版本单独记录。没有 develop、长期 release 分支，也不要求一个个人项目配置第二人审批。

## 1. 授权与默认行为

用户决定功能／任务范围，Agent 主动完成 Git 与 GitHub 全流程：检查、建分支、隔离工作区、实现与验证、精确暂存、签名提交、推送、PR、CI 与审查修复、合并、Issue／看板收尾和本地同步。选定任务已包含这些交付动作，不在 push、PR 或 merge 前逐步询问。用户明确要求只做本地或暂不合并时，按该次限制执行。

**共享 main 只通过 GitHub PR 整合。** 本地通过后推送任务分支，准备可审查的 PR，当前必需 CI 与自审通过后完成远端合并，再同步本地 main。此规则替代建仓前的自动本地整合默认。

发布与部署按选定的上线目标推进，见 [发布流程](releases.md)。丢弃用户工作、删除未保留资料、改写共享历史或真实服务写入仍须有对应的明确范围；普通交付遇到分支、冲突、CI 等工程问题由 Agent 处理，不另设审批门槛。

## 2. 开始与同步

```bash
git status --short --branch
git diff --stat
git diff --cached --stat
git log -5 --oneline
git worktree list
```

先看路径再看内容，保护已有暂存和未提交工作。按需 fetch 已确认的远端后检查 ahead/behind；网络不可用可继续本地，明确基线未刷新。不盲目 pull、不全仓 stash、不 reset 清场。

main 干净且可快进时使用 `git merge --ff-only origin/main`。若有本地独有提交，先保存引用并判断归属，把应交付内容放到任务分支；不得 reset 丢弃。任务分支从核对过的 main 建立，名称简短并描述工作主题，例如：

| 工作主题 | 示例 |
|---|---|
| 功能 | `feat/watch-calendar` |
| 修复 | `fix/episode-focus` |
| 重构 | `refactor/history-model` |
| 文档 | `docs/maintenance-workflow` |
| 工程／依赖 | `chore/update-dependencies` |

使用简短英文和连字符。现有 `feat/`、`fix/`、`refactor/`、`docs/`、`chore/` 前缀可继续使用，`episode-focus` 这样的主题名也可以；不校验或强制类型前缀，不为命名重开分支。Issue 编号按需加入，例如 `42-episode-focus`，不强制每个分支先有 Issue。默认不使用执行工具或 Agent 名称。

分支名帮助在多个未合并工作之间定位，commit message 解释一次逻辑变化，PR 解释这组变化的结果。同一分支可以包含修复、测试和文档等多种提交，名称无需重复每个提交内容。真正需要保持的是一个可审查目标、分支存活时间短、及时整合；前缀形式不影响这些性质。

已有 PR 需要主线新变化时 merge `origin/main` 到任务分支，解决冲突后重验。默认不 rebase／amend 已共享提交；不依赖 force push。

## 3. worktree 与检查点

普通任务复用当前目录；并行预览、插入紧急修复、历史 bisect 或当前目录有无关工作时才用 worktree。优先使用受管 worktree。每份实例使用独立数据库、端口和临时配置，worktree 不隔离外部账号或运行数据。

大重构开始前记录基线 HEAD；必要时保存不覆盖的本地 `checkpoint/<日期>-<目的>` 引用。未完成探索可作明确的本地 WIP 提交，不当作可交付版本。代码引用不能替代数据库一致性备份。

## 4. 提交

一个提交描述一个逻辑变化，必要的代码、测试、契约一起提交。沿用 `fix(collection): …`、`feat(history): …`、`docs(workflow): …` 等简短前缀与中文说明；不为格式另加阻塞工具。

精确暂存路径／块，审阅 staged diff，运行 `git diff --cached --check`，只提交实际验证的内容。禁止 `git add .` 收入无关修改、数据库、备份或秘密。提交后读取真实 ID 和签名；签名存在与本机信任验证分开报告。Bitwarden 不可用时保留结果，不关闭签名或生成私钥。

## 5. PR 与合并

1. 验证并自审后，推送当前任务分支，开 Draft 或正式 PR；内容使用 [PR 模板](../../.github/PULL_REQUEST_TEMPLATE.md)。工作仍在探索时 Draft 有用，小修改无需人为等待。
2. 完整解决普通开发 Issue 时使用 `Closes #N`，合入默认分支后自动关闭。部分实现、大任务的一步或明确要求生产生效／真实联调的任务使用 `Refs #N`，达到该任务验收后才关闭。没有 Issue 的小修复可直接 PR。
3. 等当前 PR 的实际必需 CI 通过，处理所有相关意见；当前 main 规则要求分支最新，不能用旧 commit 的绿灯代替。单人自审即可，不制造虚假 approval。
4. 默认用 **merge commit** 保留已签名的小提交及 PR 边界，与现有仓库一致。只有未合并的探索提交较多且已明确选择时才 squash；不对共享历史美容重写。
5. 当前必需 CI 与自审通过后，通过 GitHub 完成合并；本地 main 再 fetch／快进到远端结果。只有用户明确暂不合并时，才停在可合并 PR。
6. 按所选任务验收逐项核对 Issue 是否应关闭、Project 是否为 Done；已满足结束条件的继续完成并回读，尚缺真实验收的明确保留 open 与下一步。不能把常规远端交付留给用户再发一次指令。

远端目前启用合并后删分支设置；实际授权合并包含 GitHub 按已知设置清理该已合并分支。手工删除本地分支／worktree 前确认修改与忽略文件已保留；不清理未合并的实验或用户数据。

## 6. 修复与撤回

优先新增修复或 revert 提交，经同一验证／PR 路径进入 main。局部退回只恢复需要的行为；查找丢失引用使用 reflog 后建立恢复分支，不 reset 试错。

代码回退不撤销数据库迁移、用户新增资料或 Bangumi 操作。涉及数据先按 [发布与恢复](releases.md) 判断兼容性；破坏性迁移优先前向修复。保留旧数据到用户允许清理。

## 7. 交付给用户

用普通语言交代：用户现在得到什么、如何验证、本地签名提交／分支、PR／合并状态、上线与数据状态。没有推送就是本地结果，不叫远端备份；没有上线就不说用户正在使用新版。

选择依据是 [GitHub flow](https://docs.github.com/en/get-started/using-github/github-flow) 的轻量分支模式；签名、默认 merge 与授权边界是本项目的具体取舍。
