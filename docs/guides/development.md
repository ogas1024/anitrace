# 本地开发指南

运行命令在 [本地运行与数据工具](local-development.md)，工作方式见 [CONTRIBUTING](../../CONTRIBUTING.md)。以下命令从仓库根目录执行；工具版本固定在 [mise.toml](../../mise.toml)，依赖固定在 uv.lock 和 pnpm-lock.yaml。

## 准备环境

```bash
uv sync --project backend --frozen
pnpm --dir frontend install --frozen-lockfile
```

mise 管理 Python／Node，Python 一律经 uv，Node 包用 pnpm。只为当前任务安装缺少的工具；macOS 新增系统工具按全局 Dotfiles 包清单约定处理，不自行改用户全局配置。

demo 使用独立库；正式开发使用单独临时数据目录，不复用运行服务器的数据。配置只参考不含秘密的示例，禁止读取 `.env`、凭据或扫描 `.recovery/`。离线依赖已缓存才使用 `--offline`；沙箱不能访问默认 uv 缓存时可临时设 `UV_CACHE_DIR=/tmp/anitrace-doc-uv-cache`。

## 检查命令

命令与 [CI](../../.github/workflows/checks.yml) 对齐，按 [验证规范](../maintainers/verification.md) 选用：

```bash
# 后端
(cd backend && uv run --frozen pytest -q)
# 前端：包含组件入口检查、类型与生产构建
pnpm --dir frontend test
pnpm --dir frontend build
# 文档、维护脚本、发布元数据
uv run --project backend --frozen python scripts/check_docs.py
uv run --project backend --frozen python -m unittest discover -s scripts/tests -v
uv run --project backend --frozen python scripts/release_metadata.py --source-check
# Shell / Actions（需要已安装相应工具）
shellcheck docker/entrypoint.sh
actionlint
```

没有独立的通用 lint 命令，不编造 `pnpm lint`。CI 按完整 PR／push 差异选前后端；未知范围／共享契约／工作流／手动运行做完整检查。文档与脚本检查总是执行，不能用 path filter 让必需检查永久 pending。

观看 UI 的合成浏览器回归入口为 `scripts/verify_h06_browser.mjs`，需已安装的 Playwright（可通过 `ANITRACE_PLAYWRIGHT_MODULE` 指定模块路径）及本机 Chrome。先构建前端，以 `ANITRACE_H06_SUITES=dialogs,hover,episodes,controls,motion` 选择相关套件；`dialogs` 检查共享原生弹窗的桌面居中、手机底部定位、长内容滚动和资源草稿／回焦。用户正在本地体验时用 `ANITRACE_H06_UI_PORT=18014` 为这些 UI 套件另选空闲端口，保留体验服务及其数据库。脚本会拒绝占用中的端口，不停止已有服务。

Emby 自动关联回归用 `ANITRACE_H06_SUITES=media-link,auxiliary,emby-enabled`，分别覆盖自动关联／人工失败恢复、旧记录／章节对应及已启用的播放记录；使用 18009／18006／18007 的独立合成数据库与 fake HTTP，禁止真实外网。`media-link` 保存深浅色及桌面／手机截图，输出目录由脚本参数指定。

## 3. 模块改动入口

| 要改什么 | 入口 |
|---|---|
| HTTP 输入、错误、认证路由 | `backend/app/api`、`backend/app/auth` |
| 收藏、观看、资源、关联、导出 | `backend/app/services` |
| 外部协议 | `backend/app/providers` |
| 数据与迁移 | `backend/app/db`、`backend/migrations` |
| 浏览器 HTTP 与 DTO | `frontend/src/api` |
| 页面和查询 | `frontend/src/pages` |
| 共享控件、图标与业务组件 | `frontend/src/components` |
| 视觉与响应式 | `frontend/src/style.css`、[UI 契约](../reference/ui.md) |

修改前查实际调用方与测试，目录名不构成模块已稳定的保证。API 由 FastAPI 生成 OpenAPI；机器导出契约位于 [contracts](../contracts)。

## 5. 数据变更与重构步骤

列出保留的资料与关系 → 固定旧样本 → 新增迁移或转换器 → 新库／旧库测试 → 导出和恢复核对 → 记录切换及回退条件。普通迁移不改写已交付 revision，恢复不直接覆盖现用库。完整重做见 [重构指南](refactoring.md)。

## 新接口或外部站点

同时核对产品规则、API、前端 DTO、验收和导出是否受影响。已有外部调用者的破坏性变化需升级版本或明确协调迁移。资源读取先核实单个公开页面，复用 [资源契约](../reference/resource-tags.md)，不为未知站点造插件框架。

## 8. 一次交付的记录模板

```text
目标与结果：
基线／候选版本：
实际检查与证据：
数据／配置影响与恢复：
未覆盖范围或阻塞：
本地提交／PR／合并／发布／部署状态：
```

普通任务把这些放在 PR 或交付说明。长任务续接用 [工作计划](../maintainers/templates/work-plan.md)，当前能力变化才更新 STATUS。
