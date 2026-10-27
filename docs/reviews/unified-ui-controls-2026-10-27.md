# 统一图标与控件自审

2026-10-27。起点 `f664beb`，分支 `codex/unified-ui`。根据用户指出的图标比例不一、原生五态下拉与表单外观问题，完成当前页面的统一。顺序实现，同一 Agent 自审，没有独立审查。

## 选择与视觉方向

图标采用 [Lucide React](https://lucide.dev/guide/react/)，通过原 Icon 入口显式导入，保持 1.65 线宽和 currentColor。其 ISC 许可及按需构建能力已核对。交互采用 MIT 许可的 [Base UI](https://base-ui.com/react/overview/about)，安装版本分别为 lucide-react 1.62.0、@base-ui/react 1.9.0；版本与传递依赖写入 pnpm 锁文件。没有加入主题框架或字体请求。

参考用户指定的 [Forward](https://forwardplayer.com/)、[SenPlayer](https://www.senmuse.com/) 与项目既有媒体库方向，沿用石墨 `#151619`／雾白 `#f5f5f7`、面板 `#202125`／`#ffffff`、正文 `#f1f2f4`／`#22232a`。系统字体、低饱和蓝灰、轻线条和作品海报承载主要视觉。控件圆角 11px，菜单 14px，输入／菜单项约 44–46px；用填充、选中勾与焦点反馈表达状态，不增加装饰性渐变。设置按实际偏好与服务分组，不扩充功能。

设计技能的首次全局检索返回了偏营销页的高饱和娱乐方案，与本项目不符，未采用；收窄到 minimalism 后，只借鉴留白、清楚层次与减少装饰的原则，配色、系统字体与圆角以用户参考和现有产品约定为准。

## 实现与交互

- 全部图标经 Icon → Lucide；顶栏齿轮、底栏、状态、更多与表单符号来自同一家族。评分星形与时间展开箭头也通过适配器。
- 五态、收藏分类、资源标签、补录内容／轮次／章节／时间精度／结果改为共享 Select。无乐观状态更新；原远端确认、请求键、错误、未决只读确认与草稿语义不变。
- Select 浮层在普通页面挂至 body，在原生 dialog 内挂至同一个 dialog，避免 top layer 外的菜单被遮挡或变成 inert。内部菜单先处理键盘；第一下 Escape 关闭菜单并回到选择框，后续 Escape 才关闭编辑器。选中五态打开确认时单独保存回焦目标，避免指向卸载的 option。
- 文本框经 Input／Textarea 统一样式，保留原生标签、自动填充、输入法与 required。日期／月份／时刻仍使用浏览器／系统日期输入能力，外框统一；没有另造日期数据语义。
- 复选使用共享 Checkbox；立即保存的评分偏好使用 Switch；空／数字集范围使用 NumberField。禁用状态显式传到非原生控件，避免仅依赖 fieldset。数字仍以 number/null 传给既有 API，原完整范围验证保留。
- 移除过时的原生 select／checkbox CSS；修正旧 `.episode-range > span` 把新数字组件误当整行提示的选择器。样式集中在 controls.css，后续 Agent 的入口规则写入 AGENTS 与 UI 规范。

## 验证

- 前端 **45 passed**：原 43 项加 2 项跨文件入口检查，阻止页面手画 SVG、直接导入图标库、绕过共享表单组件或直接使用 Base UI；不以这些检查替代浏览器验收。
- TypeScript strict／Vite 生产构建通过。主 JS 约 555 kB、gzip 178 kB；Vite 的 >500 kB chunk 提示如实保留，没有提高阈值屏蔽。首次接入增加了控件交互代码，当前没有做分包优化或性能基准，不能声称体积无成本。
- [控件专项脚本](../../scripts/verify_ui_controls_browser.js)：真实应用＋临时合成库；键盘 Home／方向键／Enter、两层 Escape／portal／回焦、资源人工标签与草稿、保存中禁用及单次失败不重试、数字加减／方向键／空范围／数字 API 输入、必选章节不误提交、开关保存／刷新／失败保留、减少动态效果。Emby 候选和失败通过浏览器响应拦截，未连接真实服务。
- [五态与撤销](../../scripts/verify_state_watching_browser.js)在新临时库通过；另一个新临时库顺序运行[日常体验](../../scripts/verify_history_experience_browser.js)和[观看计数](../../scripts/verify_local_viewings_browser.js)通过。更新的是选择控件的操作方式与取值读取，没有删除业务断言。前两次脚本因前置库不是全新、异步菜单／偏好尚未就绪失败，明确重建临时实例或等待实际状态后再验，没有修改业务预期。
- 1440／390／320px 媒体墙、设置与表单无横向溢出；浅色 320px 选择浮层、Tab／Shift+Tab 也已检查，设置另验 844×390 横向。查看实际深浅色截图、手机资源表单和数字控件；未做完整 WCAG 审计、真实 iOS／Safari 或屏幕阅读器测试。文档和 diff 检查结果见 STATUS。

截图均为公开海报＋合成收藏／经历／服务数据：[五态深色](../ui-controls-state-dark.png)、[浅色窄屏五态](../ui-controls-state-light-mobile.png)、[设置深色](../ui-controls-settings-dark.png)、[设置浅色手机](../ui-controls-settings-light.png)、[资源手机](../ui-controls-resource-mobile.png)、[数字控件](../ui-controls-number-mobile.png)、[补录选择](../ui-controls-editor-mobile.png)。

## 数据与交付边界

没有后端、API、数据库迁移或导出格式变更，没有读取秘密／真实配置，也未升级或写入现用正式／demo／18003 数据库。浏览器写入仅发生在独立 18004 的临时合成实例；此前各轮验收的历史截图保留，本轮使用新截图文件。

本地实现与浏览器合成验收完成；真实只读联调、真实写入、部署、push／远端 PR 未执行。H04／H06、可选 H05 与旧 P5 不在本轮范围。Git 按项目委托签名提交并本地整合，结果在最终交付中报告。
