# AniTrace

给自己用的 Bangumi 前端：浏览收藏、记录观看经历，也保留与资源和 Emby 的联系。

作品与海报优先，编辑按需展开。没有社交、下载或播放功能；没有 Emby，也能完整使用收藏与观看记录。

## 能做什么

- **管理收藏**：搜索作品，查看详情，在想看、在看、看过、搁置和抛弃之间切换。
- **记录观看**：记集、补录、再次观看，通过作品时间线和总时间线回看经历。
- **整理辅助信息**：保存当前资源、原始标题与人工标签，确认 Emby 关联并查看入库状态。
- **保留自己的资料**：JSON 导出、离线导入、一致性备份和隔离恢复。

MVP 已完成首次部署，后续在实际使用中持续修改。具体已验证范围、线上与候选版本的区别、可选功能限制统一记录在 [当前状态](docs/STATUS.md)。

## 快速试用

本机示范无需真实服务凭据。准备 [mise.toml](mise.toml) 中的 Python／Node，以及 uv、pnpm；从仓库根目录分别打开两个终端。

后端：

```bash
cd backend
uv sync --frozen
uv run --frozen python -m app.cli init-demo
uv run --frozen python -m app.demo
```

前端：

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev:demo
```

打开 <http://127.0.0.1:5173>。公开作品素材是真实的，收藏和入库状态是合成示范；demo 仅供本机开发。正式登录、服务配置与数据操作见 [本地运行指南](docs/guides/local-development.md)。

## 文档入口

| 要做什么 | 从这里开始 |
|---|---|
| 查看当前能力与限制 | [STATUS](docs/STATUS.md) |
| 记录问题或灵感 | [GitHub Issues](https://github.com/ogas1024/AniTrace/issues/new/choose)，一句原话即可 |
| 记录之后怎么整理和安排实施 | [操作示例](CONTRIBUTING.md#已经记录了-issue接下来怎么操作) |
| 挑选候选、看当前工作 | [项目看板](https://github.com/users/ogas1024/projects/1) |
| 开发、修复或整体重构 | [维护流程](CONTRIBUTING.md) · [开发指南](docs/guides/development.md) |
| 使用 Agent 协作 | [AGENTS](AGENTS.md) |
| 部署、升级和恢复 | [容器手册](docs/guides/containers.md) · [发布流程](docs/maintainers/releases.md) |
| 查产品规则、架构与接口 | [文档地图](docs/README.md) |

## 怎样长期维护

使用中遇到的问题和灵感随手记到 Issue。需要时让 Agent 批量提炼、去重、拆分并建议任务顺序，再按意愿和可用 AI 额度选择实施；整理不会自动开工。每次围绕一个结果开短期分支，通过验证和 PR 合入 main；小修复可以直接 PR。看板帮助挑选和跟踪，状态不必逐列经过。

用户用自然语言决定目标，Agent 完成调查、实现、测试、自审、文档与本地签名提交，并在授权内处理 GitHub 交付。普通开发 Issue 随解决它的 PR 合并而关闭，Release 与部署记录说明实际上线版本；按需要批量发布。详见 [维护流程](CONTRIBUTING.md) 与 [GitHub 工作流](docs/maintainers/github.md)。

当前采用 React + TypeScript + Vite、FastAPI + Python、SQLite，一个 Docker 部署单元。产品、界面、技术栈与数据模型都可以重新设计；每次重做明确保留哪些资料，并验证转换与恢复。现行文档随行为更新，历史计划和证据保留供追溯。
