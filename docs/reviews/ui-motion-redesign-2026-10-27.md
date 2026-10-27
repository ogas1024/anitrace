# shadcn 与动作体验重做自审

2026-10-27，起点 `d2b05b2`，分支 `codex/ui-motion-redesign`。用户否定上一轮通用圆角控件、图标替换和缺少动效的结果；本轮按截图和新反馈重做。同一 Agent 实现与自审，没有独立审查，也不把交互测试称作用户审美验收。

## 设计与技术

- 正式接入 **shadcn/ui + Tailwind CSS v4**。用官方 CLI 的 `@shadcn`／`base-nova` 注册表生成项目拥有的 Button、Input、Textarea、Select、Checkbox、Switch、Field、ToggleGroup 及其组合源码，放在 `components/primitives`。页面复用 `components/ui` 的业务入口；按钮批量迁入共享变体，媒体墙筛选改为 ToggleGroup，登录表单采用 Field 组合。不是只加依赖或改名称。
- shadcn 官方目前提供 Base UI、Radix 等底座；这轮使用其官方 Base UI 版本，保留已验证的 Select／Checkbox 行为和可空 NumberField。来源：[Vite 接入](https://ui.shadcn.com/docs/installation/vite)、[Button](https://ui.shadcn.com/docs/components/base/button)、[Select](https://ui.shadcn.com/docs/components/base/select)。CLI 新增重复 cn 包后，源码统一改用本项目 `lib/utils.ts` 并移除重复依赖。
- Tailwind／Vite 插件 **4.3.3**，tw-animate-css **1.4.0**，Motion **14.7.1**；声明和锁文件一致。颜色从既有石墨 `#151619`／雾白 `#f5f5f7`、正文 `#f1f2f4`／`#22232a` 延续，系统字体；新增淡蓝灰选中与焦点。source variants 与语义 tokens 控制外观，legacy CSS 放在独立层，避免旧规则压住组件。
- 用户参考中的借鉴点是动作轻重、内容与背景层次、图标空间和连续反馈；没有照搬播放器侧栏、播放、音轨或社区功能。主要动作胶囊，辅助操作以文字／图标减轻，输入／数字区与浮层用不同曲率。设置移除重复卡片边框；详情去掉重复的“作品详情”眉题，作品与海报优先。
- 从正常 Git 历史 `f664beb` 提取四个原导航路径，在 Icon 适配器集中保留为 `nav_*`，实际浏览器核对路径；其他图标继续经 Lucide。此前“所有图标必须换成库图标”的约束已按用户新偏好修订，仍禁止页面各画一套。未读取退役 `.recovery`。

## 动作行为

- Motion 的路由退场／入场约 120／260ms；退场区域 inert，阻止过渡中的旧控件接收操作。query 改动不重新播放整页过渡；没有逐张海报入场或自动滚动。
- 桌面／手机导航采用共享布局指示与弹簧过渡；[LazyMotion](https://motion.dev/docs/react-lazy-motion) 特性单独加载。按钮按压到 96%，辅助操作有轻量 hover；开关滑动／勾选反馈、200ms 菜单展开和面板方向性入场／原生关闭过渡。
- Select 保留原生 dialog 内 portal、双层 Escape、焦点返回、禁用和 required。原来的确认后才发布状态、未决只读确认、人工值、保存失败与草稿边界保持；没有修改 API 或数据库。
- reduced-motion 通过 MotionConfig、hook 与 CSS 一起处理，页面／面板／按压移动关闭，功能和焦点保持。原生 dialog 的离散 display／overlay 过渡依赖浏览器支持；未实测的 Safari／iOS 不宣称通过。

## 验证与实际效果

- 前端 **45 passed**，strict TypeScript／Vite 构建通过。入口检查按“共享适配器内保留已确认四图形”更新，仍阻止页面 SVG、直接图标库导入和绕过共享表单／底座入口；未删业务测试或放宽断言。
- 独立 18004 合成实例：全新库跑五态／撤销脚本通过，另一个新库顺序跑日常体验与观看计数通过；控件专项通过键盘、两层 Escape、人工标签／草稿、保存中禁用、失败不重试、数字范围、必选章节、偏好保存／刷新／失败与 reduced-motion。所有外部 provider 为 fake，媒体候选和失败响应使用浏览器拦截。
- [动效专项](../../scripts/verify_ui_motion_browser.js)在最终构建通过，读取实际运行中帧：页面 opacity `0.104`、导航矩阵位移约 `-79px`、手机面板从 `translateY(36px)` 入场、菜单动画 200ms、按压 scale `0.96`；减少动态时面板 transform none／活动动画 0。数值是本轮采样，不是永久固定断言。
- 末尾复查发现 44px 筛选组在 320px 工具栏挤出边界，已改为最窄档两行布局并保留点击尺寸；ToggleGroup 选中与 URL 同步也已检查。1440／390／320px 的详情／表单与媒体墙检查、设置横向、深浅色实际渲染通过；手动录制的[约 7.5 秒操作演示](../ui-motion-preview.mp4)已抽帧查看，内容为合成收藏／经历和公开海报。[桌面详情](../ui-motion-work-dark.png)、[手机浅色详情](../ui-motion-work-light-mobile.png)、[浅色表单](../ui-motion-form-light-mobile.png)、[桌面设置](../ui-motion-settings-dark.png)、[手机设置](../ui-motion-settings-light-mobile.png)。没有真实设备／屏幕阅读器／完整 WCAG／帧率基准验收。
- 当前初始 JS 约 **655 kB / gzip 213 kB**，单独的 Motion 特性约 **94 kB / gzip 32 kB**，CSS 约 **97 kB / gzip 18 kB**。保留 Vite 的 >500kB 提示，没有提高阈值掩盖成本。动效与组件能力有体积成本，未做进一步按页面拆包。

## 数据与交付边界

仅改前端与相关文档，无后端、API、迁移或导出变更；没有读取秘密或真实配置，没有操作正式／demo／原 18003 数据库。18004 每次新建临时合成库；历史截图先保存在临时证据目录后恢复原文件，本轮截图和视频另存。测试服务收尾停止，原体验服务保留；刷新 18003 会加载当前构建，无需重启后台。

本地实现、前端检查与合成浏览器验收完成，真实只读联调／真实写入／部署／push／远端 PR 未做，后端套件因未改动而未重跑。H04／H06、可选 H05 和旧 P5 保持独立。本地 Git 按已委托工作流签名提交并整合，最终结果见交付消息。
