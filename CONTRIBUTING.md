# 维护 AniTrace

日常反馈在 GitHub Issues，当前实现与验证范围在 [STATUS](docs/STATUS.md)，工程入口在 [文档总览](docs/00-index.md)。完整操作见 [GitHub 维护流程](docs/24-github-workflow.md)。

## 记录与整理

手机 GitHub 的“随手记下”或空白 Issue 都可用。只写原话也足够，截图／设备／时间／版本按需补充。默认进入 `stage:inbox`，不启动编码 Agent。

Agent 整理时保留原话，分开记录观察、期望、假设和已经核实的依据。信息不足标为待核实；临近执行再读必要代码与当前运行版本，不为每条灵感扫描全仓库。

`stage:ready` 仅表示候选工作；只有用户明确选择任务才开始实现。实现后先 `stage:await-release`，确认实际上线和结果后关闭 Issue。PR 用 `Refs #编号`，避免合并时过早自动关闭。

## 实现与检查

按 [AGENTS](AGENTS.md) 和 [Git 工作流](docs/17-git-workflow.md) 处理短期分支、签名提交和数据保护。关联 Issue，说明用户能观察的验收结果；没有对应 Issue 的小修复可以直接说明范围。

```bash
uv sync --project backend --frozen
(cd backend && uv run --frozen pytest -q)
uv run --project backend --frozen python scripts/check_docs.py
uv run --project backend --frozen python -m unittest discover -s scripts/tests -v
uv run --project backend --frozen python scripts/release_metadata.py
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend test
pnpm --dir frontend build
shellcheck docker/entrypoint.sh
```

CI 的动作、脚本检查和源码检查不代替本轮相关的浏览器验收。数据／迁移修改需核对旧资料的含义、关联、备份与恢复。

## 发布

准备对应版本的 `.github/releases/vX.Y.Z.json` 与 Markdown，统一应用版本，更新锁文件，在副本核对迁移。手动运行 **Prepare release**，通过源码检查和双架构容器验收后生成私有 GHCR 镜像、清单和 GitHub draft release。

发布说明审核后再发布 Release；生产更新单独授权，按 digest 部署。CI、Issue、Dependabot 和创建 Release 都没有生产服务器权限。不要自动合并依赖 PR，不用镜像自动更新器切换现用库。
