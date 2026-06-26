# MaaVic3

> 基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 的 **Victoria 3** 自动化辅助工具。
> 完全采用 CV 方法（TemplateMatch / FeatureMatch / ColorMatch + OCR）获取状态、模拟输入执行操作，**不依赖内存读取**；Python Agent 承载复杂决策。

![Python](https://img.shields.io/badge/Python-3.13+-blue?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows-blueviolet)
![Game](https://img.shields.io/badge/Victoria%203-1.13.x-9b59b6)
![License](https://img.shields.io/badge/License-AGPL--3.0--only-red)

[English](./README_en.md) | 简体中文

---

## 功能列表

当前已实现的读取/操作能力（对应 `agent/panels/` 各模块）：

| 模块 | 入口 | 功能 |
|------|------|------|
| 顶栏状态 | 回归 OCR | 官僚力 / 威望 / 影响力 / 商船 / 金钱 + GDP / 识字率 / 生活水平 / 人口 / 激进派 / 忠诚派 / 恶名（12 项数值） |
| 政治（F1） | `politics.py` | 概览页（政体 / 合法性 / 统治者 / IG 势力）+ 政府 / 法律 / 机构 三标签页 |
| 预算（F2） | `budget.py` | 概览页收支明细 + 地区 tab（可排序）+ 资产 tab（黄金储备 / 投资池 / 信贷） |
| 地区 tooltip | `state.py` | 中键点击预算地区名 → 差异检测定位 tooltip → 解析（类型 / 整合 / 城镇化 / GDP / 赋税 / 人口 / 生活水平 / 劳动力 / 特质） |
| 地区面板建筑 | `state_panel.py` | 地区面板 建筑 tab → 滚动逐帧 OCR 读取所有建筑（名称 / 分类 / 规模等级 / 收益）+ 劳动力汇总 |
| 生产镜头建造 | `production_lens.py` | 底部生产镜头 → 4 分类 tab → 选建筑 → 建造互动面板列出可建地区 → 点「+」下达建造（带验证） |
| tooltip 捕获 | `tooltip.py` | 中键 hover → 差异检测 → OCR + `£` 货币符号补全 |
| 默认状态检测 | `idle_checker.py` | 单次全屏 OCR 判断当前是否为主界面（无面板 / 非暂停菜单） |

> 决策/自动化闭环仍在迭代中；当前主要为「状态读取」能力层。

---

## 快速上手

### 环境依赖

- Windows 10/11（游戏为 Win32 原生）
- Python 3.13 及以上（已验证 3.13.x；3.14 亦可）
- Victoria 3 游戏已启动并在窗口中（**不可最小化**，截图方式会失效）
- 游戏版本 1.13.x；分辨率建议原生 1920×1080（工具内会自动缩放）

### 安装

```powershell
git clone https://github.com/LingZichao/MaaVic3.git
cd MaaVic3
pip install -r requirements.txt
```

### 运行示例

```powershell
# 验证 MaaFramework 在 Vic3 上的截图/点击链路
python tools/tools_root/verify_env.py

# 读取预算面板（需游戏已加载存档、建议先暂停）
python tools/tests/test_budget.py

# 读取政治面板
python tools/tests/test_politics.py

# 读取某地区建筑列表（先打开预算面板 → 地区 tab）
python tools/tests/test_state_panel.py

# 生产镜头下达建造
python tools/tests/test_production_lens.py
```

> 顶栏次级图标行（GDP/识字率/...）默认隐藏，需 hover 顶栏触发，详见 `tools/tests/test_ocr.py`。
> 所有测试脚本通过 `tools/_harness.py` 共享连接样板（找窗口 / 初始化 Toolkit / 构造 ctrl+tasker）。

---

## 项目结构

```
MaaVic3/
├── assets/
│   ├── interface.json            # ProjectInterface 声明（入口）
│   ├── interface_zh.json        # 中文翻译
│   └── resource/                # 资源包
│       ├── pipeline/            # 任务流水线（JSON，递归读取）
│       ├── image/               # 模板图 / 特征图
│       └── model/ocr/           # PaddleOCR ppocr_v4 zh_cn 模型
├── agent/
│   ├── core/                    # 基础设施：PanelBase / ScrollReader / idle_checker
│   ├── panels/                  # 各面板读取器（politics / budget / state / ...）
│   └── data/                    # 生成数据表（building_names 等）
├── tools/
│   ├── _harness.py              # 连接游戏 + 构造 tasker 的共享样板
│   ├── tests/                   # 功能测试脚本
│   ├── diag/                    # 调试 / 诊断脚本（截图/框检/滚动定位）
│   ├── gen/                     # 资源生成脚本（building_names / debug 图）
│   └── tools_root/              # 通用脚本（verify_env 等）
├── .github/workflows/           # CI（ruff + JSON 校验）/ Release 打包
├── AGENTS.md                    # ★ 开发指南（.gui → ROI → pipeline → agent 工作流）
├── PLAN.md                      # 早期开发计划（已归档，见顶部说明）
├── pyproject.toml               # 工具配置（ruff / isort / 行宽 100）
├── requirements.txt             # 运行依赖
└── README.md / README_en.md
```

---

## 运行原理

1. **截图**：MaaFramework 默认长边缩放到 **1280×720**（`FramePool | PrintWindow`，支持后台）；所有 pipeline ROI 均基于 1280×720 坐标系。
2. **状态获取**：纯 CV —— OCR（PaddleOCR zh_cn）读数值，TemplateMatch/FeatureMatch/ColorMatch 定位 UI。OCR 前将图像放大 2× 提升小字识别率。
3. **滚动手法**：`post_mouse_wheel` 通过 `WM_MOUSEWHEEL` 触发；物理光标需先 park 到滚动条 `(403, 400)` 避免触发 hover tooltip 遮挡。
4. **模拟输入**：`SendMessageWithCursorPos`（鼠标）/ `PostMessage`（键盘）后台执行，短暂抢占光标。
5. **决策**：Python Agent 解析 OCR → 结构化 dataclass → 调度后续点击。

详见 [AGENTS.md](./AGENTS.md) 的「从 .gui 推导 ROI」一节。

---

## 开发指南

请先阅读 [AGENTS.md](./AGENTS.md)，它是本项目的**唯一权威开发指南**，涵盖：

- Victoria 3 `.gui` 文件语法与坐标推算流程
- 快捷键 → scancode → Windows VK 码映射
- 截图校验 / OCR 验证 / ROI 微调工作流
- 各面板坐标速查表、滚动条坑、OCR 错字规范化等踩坑记录

### 脚本分类

| 目录 | 用途 |
|------|------|
| `tools/tests/` | 功能验证脚本（需游戏运行），命名 `test_<module>.py` |
| `tools/diag/` | 一次性诊断 / 截图分析，命名 `diag_*` / `debug_*` / `stress_*` |
| `tools/gen/` | 资源生成脚本，产物提交进 `agent/data/` 或 `assets/resource/` |
| `tools/tools_root/` | 不分类的通用工具（如 `verify_env.py`） |

### 代码风格

- 行宽 100，UTF-8，LF，4 空格缩进（JSON 同 4 空格）。
- Agent 模块每个面板一个文件：`@dataclass` 结果类 + 面板类 + 静态解析方法。
- 面板读取器继承 `agent.core.PanelBase`，复用 `_park_mouse` / `switch_to_tab` / `_ocr_task`。
- 新增 pipeline JSON 一律设 `"order_by": "Vertical"`，agent 层按 `(y, x)` 兜底排序。

---

## 适配说明

- **游戏版本**：1.13.8。Vic3 更新可能调整 `.gui` 布局，ROI 需重新校验。
- **分辨率假设**：设计分辨率 1920×1080 → 截图 1280×720，工具内固定 ÷1.5；非该比例需重算。
- **后台运行**：窗口不能最小化；以管理员权限运行游戏时工具亦需管理员。
- **OCR 局限**：`£` 等特殊符号不在 `keys.txt`，由 agent 层 `_normalize_money_text` 补全。

---

## 鸣谢

- [MaaFramework](https://github.com/MaaXYZ/MaaFramework) — 基于图像识别的自动化黑盒测试框架
- [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) — OCR 模型等通用资源
- [M9A](https://github.com/MAA1999/M9A) — 工程结构与工作流参考
- [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) — ppocr_v4 zh_cn 识别引擎

---

## License

本项目使用 [GNU Affero General Public License v3.0](./LICENSE)（AGPL-3.0-only），与 MAA 社区生态保持一致。