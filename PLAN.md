# MaaVic3 开发计划

> 基于 MaaFramework 的 Victoria 3 自动化辅助工具

> **⚠️ 归档说明**：本文件为项目早期的分阶段开发计划，记录了阶段 0/1 的验证结论，
> 保留作历史参考。当前项目的**权威入口文档**为 [`README.md`](./README.md)，
> **权威开发指南**为 [`AGENTS.md`](./AGENTS.md)（含 .gui → ROI → pipeline → agent
> 的完整工作流、各面板坐标速查、踩坑记录）。本计划中描述的目录结构（如 `construction.json` /
> `economy.json` / `research.json` 等占位 pipeline）尚未落地，实际进度以仓库现状为准。

## 一、项目定位

利用 **MaaFramework(图像识别 + 模拟输入 + Agent)** 实现 Victoria 3 的自动化运营。完全采用 CV 方法获取状态、模拟输入执行操作,不依赖内存读取(内存逆向不可靠,已放弃)。

- 图像识别(TemplateMatch / FeatureMatch / ColorMatch):定位 UI 元素(按钮/面板/列表项)
- OCR:读取游戏内数值(国库/人口/建筑队列/市场等),替代内存读取
- 模拟输入(SendMessageWithCursorPos / PostMessage):后台执行点击/按键/滑动
- Agent(Python):承载复杂决策逻辑,数据源全部来自 CV + OCR

## 二、技术选型

| 项 | 选择 | 理由 |
|----|------|------|
| 集成方案 | JSON Pipeline + Agent(方案二) | 核心流程可视化,复杂决策可托管 |
| 语言 | Python(已熟练) | MaaFramework 原生绑定,生态成熟 |
| 控制器 | Win32 | Vic3 是 Windows PC 原生游戏 |
| 截图 | `FramePool \| PrintWindow` | 支持后台,阶段0已验证可用 |
| 鼠标 | `SendMessageWithCursorPos` | 后台操作,短暂抢占光标,阶段0已验证游戏有响应 |
| 键盘 | `PostMessage` | 后台按键 |
| 状态获取 | 纯 CV(TemplateMatch/FeatureMatch/ColorMatch + OCR) | 内存逆向不可靠,已放弃;OCR 读数值兜底 |
| 通用 UI | MFAA / MXU / MPE 二选一 | 运行调试 + 打包分发 |

## 三、环境信息(已确认)

- 游戏路径:`E:\SteamLibrary\steamapps\common\Victoria 3`
- 用户:`ling`,文档:`C:\Users\ling\Documents\Paradox Interactive\Victoria 3`
- 游戏版本:1.13.8
- 游戏窗口:`class=SDL_app`,`title=Victoria 3`(阶段0已确认,hwnd 随启动变化)
- 已开 debug 模式,console 可用(explorer/inspect_country 等,辅助开发调试,非运行时依赖)
- 截图默认长边缩放到 1280(截图 1280x720,原始 1920x1080);pipeline 坐标基于截图尺寸
- 内存逆向路线已放弃:ASLR 下 base 变,RVA 跨启动稳定但 .rdata 字符串无法收敛到具体数值,不可靠

## 四、项目架构

```
MaaVic3/
├── interface.json                 # ProjectInterface 声明(入口)
├── interface_zh.json              # 中文翻译
├── README.md
│
├── assets/
│   └── resource/                  # Bundle
│       ├── image/                 # 模板图/特征图(按功能分子目录)
│       │   ├── button/
│       │   ├── panel/
│       │   └── number/
│       ├── model/ocr/             # OCR 模型(从 MaaCommonAssets 下载)
│       │   ├── det.onnx
│       │   ├── rec.onnx
│       │   └── keys.txt
│       └── pipeline/              # 任务流水线(递归读取)
│           ├── _global.json       # 通用节点(返回主菜单/等待画面静止等)
│           ├── construction.json  # 建造
│           ├── economy.json       # 经济/税收/贸易
│           ├── research.json      # 科技
│           ├── diplomacy.json     # 外交
│           └── politics.json      # 政治/法律/利益集团
│
├── agent/                         # AgentServer(复杂决策)
│   ├── main.py                    # 入口:注册 custom_* + 启动
│   ├── recognition.py             # 自定义识别器(融合多 ROI OCR/模板结果)
│   ├── action.py                  # 自定义动作
│   └── state.py                   # 状态聚合:从 CV/OCR 结果结构化游戏状态
│
├── config/                        # 运行时生成
└── debug/                         # 运行时生成(日志/可视化)
```

## 五、分阶段计划

### 阶段 0:环境验证(先行,1-2 天) ✅ 已完成

目标:确认 Maa 在 Vic3 上截图/点击可用,排除底层障碍。

- [x] 安装 `maafw`(`pip install maafw`) → 5.11.1,Python 3.14.6
- [x] 编写最小脚本:用 `Toolkit.find_desktop_windows()` 找到 Victoria 3 窗口 → `tools/verify_env.py`
- [x] 验证截图:`FramePool` / `PrintWindow` 各自能否取到有效画面 → 均可用
- [x] 验证点击:`SendMessageWithCursorPos` 能否点到游戏内按钮 → click job 成功,游戏有响应(画面差异 3.71)
- [x] 记录各方式的速度/兼容性,确定最终配置写入 interface.json → 见下方结论

**验证结论(2026-06-24,脚本 `tools/verify_env.py`,报告 `debug/env_check/report.json`):**

| 项 | 结果 |
|----|------|
| Victoria 3 窗口 | class=`SDL_app`,title=`Victoria 3`,hwnd 随启动变化 |
| 截图 FramePool | 可用,15-29 ms,支持后台 |
| 截图 PrintWindow | 可用,26 ms,支持后台 |
| 截图 Background(FramePool\|PrintWindow) | 可用,15-16 ms,框架自动选最优 |
| 点击 SendMessageWithCursorPos | 可用,click job 成功,游戏有响应(画面差异 3.71) |
| 键盘 PostMessage | 未单独实测,阶段1随任务验证 |
| 截图缩放 | 默认长边缩放到 1280(截图 1280x720,原始 1920x1080);pipeline 坐标基于截图尺寸 |

**最终配置(待写入 interface.json):**
- `screencap`: `FramePool | PrintWindow`
- `mouse`: `SendMessageWithCursorPos`
- `keyboard`: `PostMessage`

### 阶段 1:骨架搭建(2-3 天) ✅ 已完成

目标:可被通用 UI 加载的最小可用项目。

- [x] 创建 `interface.json`(Win32 控制器 + 单资源包 + 12 个 OCR 任务) 
- [x] 下载 OCR 模型到 `assets/resource/model/ocr/`(ppocr_v4 zh_cn)
- [x] 写 `_global.json`:返回主菜单(ESC)、等待画面静止等通用节点
- [x] 写顶栏状态读取 pipeline `topbar_state.json`:12 个 OCR 节点
- [x] OCR 验证通过:主图标行5项(官僚力/威望/影响力/商船/金钱) + 次级图标行7项(GDP/识字率/生活水平/人口/激进派/忠诚派/恶名)
- [ ] 用通用 UI(MFAA 或 MPE)加载验证(待后续)

**阶段1结论(2026-06-24):**

顶栏全部 12 项数值 OCR 识别成功(基于 1280×720 截图):

| 行 | 字段 | ROI | 示例结果 | score |
|----|------|-----|---------|-------|
| 主 | 官僚力 | [82,3,75,25] | +118 | 0.71 |
| 主 | 威望 | [156,3,75,25] | +53.7 | 0.98 |
| 主 | 影响力 | [231,3,75,25] | +806 | 0.94 |
| 主 | 商船 | [306,3,75,25] | 3.73K | 1.00 |
| 主 | 金钱 | [360,3,110,25] | 912 | 0.85 |
| 次 | GDP | [95,29,50,20] | 23.4M | 1.00 |
| 次 | 识字率 | [155,29,50,20] | 47.0% | 0.97 |
| 次 | 生活水平 | [212,29,35,20] | 10.9 | 1.00 |
| 次 | 人口 | [260,29,40,20] | 36.1M | 1.00 |
| 次 | 激进派 | [312,29,40,20] | 1.31M | 0.98 |
| 次 | 忠诚派 | [358,29,50,20] | 8.60K | 0.99 |
| 次 | 恶名 | [415,29,35,20] | (空,值为0时隐藏) | - |

> 次级图标行默认隐藏,需 hover 顶栏触发显示(用 `touch_down/move/up` 模拟鼠标移入)。

### 阶段 2:状态读取打通——CV/OCR(2-3 天)

目标:Agent 能在运行时通过 CV/OCR 拿到游戏状态(替代内存读取)。

- [ ] 建立"状态读取"ROI 模板集:国库余额、黄金储备、人口、市场等关键数值的固定 ROI 区域
- [ ] OCR 数值识别调优:Vic3 密集小字/千分位/负号/货币符号,测试 det/rec 模型准确率
- [ ] 数值解析:OCR 文本 → 结构化数值(去货币符号/千分位/单位 K/M),容错处理
- [ ] 在 `agent/state.py` 封装状态聚合接口:输入多 ROI OCR 结果,输出结构化状态
- [ ] 验证:OCR 读取值与画面显示一致(对照测试),记录误识别率与典型失败 case
- [ ] 备选:对 OCR 不稳定的字段,用 ColorMatch(颜色条/状态色)或 TemplateMatch(图标)间接判断

### 阶段 3:核心功能——建造自动化(5-7 天)

目标:首个完整业务闭环,作为后续功能的模板。

- [ ] Pipeline:进入建造菜单 → 读取各州建筑队列 → 决策 → 点击建造
- [ ] 图像部分:建筑队列图标/空位识别(TemplateMatch)、建筑名(OCR)
- [ ] Agent 决策:根据 OCR 读取的状态(国库/建材/人口/就业)选择建造目标
- [ ] 处理常见异常:金币不足弹窗、建筑队列满、州未选中
- [ ] 调试:开 `save_draw` 排查识别失败

### 阶段 4:扩展功能(按优先级迭代)

每个功能复用阶段 3 的模式(Pipeline 定位 + Agent 决策):

- [ ] 经济管理:税率调整、补贴开关、贸易路线
- [ ] 科技研究:选择研究项、切换大学
- [ ] 外交:结盟/改善关系/签订条约
- [ ] 政治:通过法律、处理利益集团
- [ ] 军事:招募/调动/作战(复杂,靠后)

### 阶段 5:打磨与分发

- [ ] 国际化(interface_zh/en)
- [ ] 版本更新检查(github release)
- [ ] 资源完整性校验(resource.hash)
- [ ] 预设配置(preset):如"和平发展"/"战时经济"一键切换
- [ ] 打包 CI(参考 MaaPracticeBoilerplate 工作流)
- [ ] 文档:用户使用说明 + 开发者扩展指南

## 六、关键技术点

1. **纯 CV 状态获取**:OCR 读数值(Vic3 密集小字/千分位/货币符号易错),需精确 ROI + 数值解析容错;对 OCR 不稳定字段用 ColorMatch/TemplateMatch 间接判断。UI 定位同样靠图像。
2. **ROI 精细化**:Vic3 UI 元素密集,每个模板图需精确 ROI,避免误匹配。
3. **画面等待**:点击后 UI 过渡动画,用 `WaitFreezes`(等待画面静止)再识别。
4. **后台运行**:`FramePool`/`PrintWindow` 支持后台,但游戏窗口不能最小化(多数截图方式失效)。
5. **版本适配**:Vic3 更新会改 UI,模板图与 ROI 需版本化管理。
6. **管理员权限**:若游戏以管理员运行,工具也需管理员(`permission_required`)。
7. **OCR 数值校验**:关键数值(国库等)建议多次采样取众数/中位数,过滤单次误识别。

## 七、风险与对策

| 风险 | 影响 | 对策 |
|------|------|------|
| OCR 数值识别不准(密集小字/千分位/货币符号) | 状态读取错误,决策失误 | 精确 ROI + 多次采样取众数 + 数值解析容错;关键字段用 ColorMatch/TemplateMatch 间接校验 |
| Win32 后台点击对 Vic3 无效 | 无法后台挂机 | 阶段0已验证 SendMessageWithCursorPos 可用;若退化回退到 `Seize`(前台抢占) |
| UI 元素识别率低 | 任务频繁失败 | 精确 ROI + 多模板 + FeatureMatch(抗变形);开 save_draw 持续优化 |
| 游戏更新破坏模板 | 识别失效 | 版本锁定 + 资源 hash 校验 + 更新流程 |
| 决策逻辑复杂度膨胀 | Agent 难维护 | 按功能拆分模块,每个决策点独立可测 |

## 八、近期行动项

1. ✅ 完成【阶段 0】环境验证脚本,确认截图/点击链路
2. 选定通用 UI(MFAA vs MPE),影响后续调试体验
3. 进入【阶段 1】骨架搭建:interface.json + OCR 模型 + 首批模板
4. 进入【阶段 2】CV/OCR 状态读取:优先攻克国库余额等关键字段的稳定 OCR
