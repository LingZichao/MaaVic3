# MaaVic3

基于 [MaaFramework](https://github.com/MaaXYZ/MaaFramework) 的 Victoria 3 自动化辅助工具。完全采用 CV 方法(TemplateMatch/FeatureMatch/ColorMatch + OCR)获取状态,模拟输入执行操作,不依赖内存读取(内存逆向不可靠,已放弃)。Agent 承载复杂决策。

## 环境依赖

- Python 3.14(已验证 3.14.6 可用)
- `maafw`(MaaFramework Python 绑定,5.11.1)
- `opencv-python-headless`(截图保存与分析)
- Victoria 3 游戏窗口(运行时需启动)

安装:

```powershell
pip install maafw opencv-python-headless
```

## 阶段0 · 环境验证(已完成)

验证 MaaFramework 在 Victoria 3 上的截图/点击链路。

### 运行验证脚本

```powershell
# 仅截图测试
python tools/verify_env.py --no-click

# 截图 + 点击测试(交互式,需游戏在主菜单)
python tools/verify_env.py

# 非交互点击测试(指定坐标)
python tools/verify_env.py --yes --click-x 960 --click-y 540
```

输出:`debug/env_check/`(截图、`report.json`)。

### 结论

| 项 | 结果 |
|----|------|
| 窗口定位 | `Toolkit.find_desktop_windows()` 可定位,class=`SDL_app`,title=`Victoria 3` |
| 截图 FramePool | 可用,~15 ms,后台 |
| 截图 PrintWindow | 可用,~26 ms,后台 |
| 截图 FramePool\|PrintWindow | 可用,框架自动选最优 |
| 点击 SendMessageWithCursorPos | 可用,游戏有响应 |

### 最终控制器配置(待写入 `interface.json`)

- `screencap`: `FramePool | PrintWindow`
- `mouse`: `SendMessageWithCursorPos`
- `keyboard`: `PostMessage`

> 注:截图默认长边缩放到 1280(原始 1920x1080),pipeline 坐标基于截图尺寸。

## 项目结构

```
MaaVic3/
├── PLAN.md                # 开发计划
├── README.md
├── tools/
│   └── verify_env.py      # 阶段0环境验证脚本
├── assets/resource/       # (阶段1起)模板图/OCR模型/pipeline
├── agent/                 # (阶段2起)AgentServer
├── config/                # 运行时生成
└── debug/                 # 日志/可视化(运行时生成)
```

详见 [PLAN.md](PLAN.md)。
