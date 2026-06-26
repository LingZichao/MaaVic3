# AGENTS.md — MaaVic3 开发指南

> 本文件供 AI Agent 及人类开发者阅读，记录本项目的关键约定与工作流。

## 1. 从 Victoria 3 游戏 .gui 文件确定 UI 布局

### 1.1 核心思路

Victoria 3 的 UI 布局由游戏目录下的 `.gui` 文件（Clausewitz GUI 系统）定义。这些文件是 **UI 结构的唯一权威来源**：元素位置、尺寸、名称、数据绑定、标签页、按钮点击行为均从中推导。

**不要靠肉眼截图猜坐标。** 先读 `.gui` 确定结构和大致位置，再截图校验，最后写入 pipeline JSON。

### 1.2 游戏文件位置

```
E:\SteamLibrary\steamapps\common\Victoria 3\game\
├── gui\                          # UI 布局定义（.gui 文件）
│   ├── topbar.gui                # 顶栏
│   ├── information_panel_bar.gui # 侧边栏按钮（F1-F10 入口）
│   ├── politics_panel*.gui       # 政治面板（概览/政府/法律/机构）
│   ├── budget_panel.gui          # 预算面板
│   ├── construction_panel*.gui   # 建造面板
│   ├── ...
│   └── shared\                   # 通用组件模板
├── input_profile\
│   ├── default.profile           # 快捷键 → scancode 映射
│   └── input_profile.md          # scancode 说明文档
└── common\                       # 游戏数据定义（法律/IG/建筑等）
```

### 1.3 .gui 文件关键语法

```text
types panel_types {
    type my_panel = fullscreen_block_window {
        name = "my_panel"                    # 元素名（可用于定位）
        position = { 0 200 }                 # 相对父元素的位置 {x y}
        size = { 48 50 }                     # 尺寸 {w h}

        blockoverride "first_button" {
            text = "OVERVIEW"                # 显示文本（localization key）
        }
        blockoverride "first_button_click" {
            onclick = "[InformationPanel.SelectTab('default')]"  # 点击行为
        }
        blockoverride "first_button_visibility" {
            visible = "[InformationPanel.IsTabSelected('default')]"  # 可见性
        }

        datamodel = "[Country.AccessInterestGroupsInGovernment]"  # 数据绑定
        raw_text = "[Country.GetNumLoyalists|D]"                   # 动态文本

        layoutstretchfactor_horizontal = 1   # 布局拉伸权重（1:1:2 = 三栏按比例）
        layoutpolicy_horizontal = expanding
    }

    template sidebar_button_size {
        size = { 48 50 }                     # 复用模板
    }
}
```

**关键提取点：**

| .gui 字段 | 用途 |
|-----------|------|
| `name = "xxx"` | 元素标识，可用于 Maa pipeline 的 `expected`/`roi` 定位参考 |
| `position = {x y}` | 相对父元素的偏移，需逐级累加到绝对坐标 |
| `size = {w h}` | 元素尺寸，ROI 的 w/h 直接取此值 |
| `text = "KEY"` / `raw_text = "..."` | 显示文本，OCR 的 `expected` 值参考 |
| `onclick = "..."` | 点击行为，判断按钮功能、标签页切换逻辑 |
| `input_action = "open_xxx"` | 快捷键绑定，查 `default.profile` 得 scancode |
| `layoutstretchfactor` | 多栏面板的宽度比例 |
| `datamodel` / `raw_text` | 数据绑定，判断该位置显示什么游戏数据 |
| `visible = "..."` | 可见性条件，判断元素何时出现 |

### 1.4 快捷键映射（default.profile）

`.gui` 中的 `input_action = "open_politics"` 对应 `default.profile` 中的：

```text
input_action = {
    name = "open_politics"
    text = "SETTING_INPUT_ACTION_OPEN_POLITICS"
    scancode = 58    # F1
}
```

scancode → Maa `ClickKey` 的 Windows 虚拟键码转换：

| scancode | 键 | VK 码（Maa ClickKey 用） |
|----------|----|--------------------------|
| 58 | F1 | 112 |
| 59 | F2 | 113 |
| 60 | F3 | 114 |
| ... | ... | 112 + (scancode - 58) |
| 41 | Escape | 27 |

> **侧边栏快捷键速查：** F1=政治 F2=预算 F3=建筑 F4=市场 F5=军事 F6=强权 F7=外交 F8=科技 F9=社会 F10=人口

### 1.5 从 .gui 到 pipeline ROI 的转换流程

```
.gui 文件                    截图校验                    pipeline JSON
─────────                   ──────────                  ────────────
position {x y}     ──→    截图 + OCR 确认    ──→     "roi": [x, y, w, h]
size {w h}         ──→    元素实际位置         ──→     "expected": ["文本"]
text "KEY"         ──→    OCR 读到的文本       ──→
onclick "..."      ──→    确认按钮功能         ──→     "key": [VK码]
input_action       ──→    查 default.profile  ──→
```

**具体步骤：**

1. **读 .gui**：找到目标面板的 `type` 定义，提取 `position`/`size`/`text`/`onclick`
2. **算坐标**：从根容器逐级累加 `position`，注意侧边栏偏移（x≈55px）和面板 `margin`/`spacing`
3. **截图校验**：用 `ctrl.post_press_key(VK)` 打开面板，`ctrl.post_screencap()` 截图
4. **OCR 验证**：对推算的 ROI 跑 `post_recognition(OCR, JOCR(roi=...))`，确认文本命中
5. **微调 ROI**：根据 OCR 实际命中位置调整 `[x, y, w, h]`
6. **写 pipeline**：将校验后的 ROI 写入 `assets/resource/pipeline/xxx.json`
7. **写 agent**：在 `agent/panels/<panel>.py` 封装打开/读取/解析/关闭逻辑；
   底层基础设施（`_park_mouse` / `_ocr_raw` / 滚动条管理 / 默认状态检测）
   复用 `agent/core/panel_base.py` 的 `PanelBase` 基类与 `ScrollReader`。

### 1.6 注意事项

- **截图缩放**：游戏原始 1920×1080，Maa 截图默认长边缩放到 1280（即 1280×720）。所有 pipeline 坐标基于 **1280×720** 截图尺寸，不是游戏原生分辨率。
- **侧边栏偏移**：侧边栏宽约 55px，面板内容区从 x≈55 开始。
- **布局是相对的**：`.gui` 的 `position` 是相对父元素的，`layoutstretchfactor`/`layoutpolicy` 会动态调整尺寸。算出的坐标只是近似值，**必须截图校验**。
- **中文字符**：OCR 模型（ppocr_v4 zh_cn）的 `keys.txt` 不含 `£` 等特殊符号，需在 agent 层后处理补全（见 `agent/panels/tooltip.py::_normalize_money_text`）。
- **版本敏感**：Vic3 更新可能改 .gui 布局。记录游戏版本（当前 1.13.8），更新后需重新校验。

---

## 2. 项目约定

### 2.1 Pipeline JSON 结构

- 每个 `.gui` 面板对应一个 pipeline JSON，放在 `assets/resource/pipeline/`
- 任务命名：`Open<Panel>` / `Close<Panel>` / `OCR_<Panel>_<Region>` / `Switch<Panel>Tab`
- OCR 任务一律设 `"order_by": "Vertical"`（从上到下），agent 层再按 `(y, x)` 兜底排序
- `ClickKey` 用 Windows 虚拟键码（F1=112, ESC=27）
- `post_wait_freezes` 用于等待面板开闭动画

### 2.2 Agent 模块结构

每个面板对应一个 `agent/panels/<panel>.py`（继承 `agent/core/panel_base.py:PanelBase`），包含：

- `@dataclass` 结果类（字段对应 .gui 中的数据绑定）
- 面板类：`open()` / `close()` / `read_xxx()` 方法
- `_ocr_raw` / `_ocr_image` / `_park_mouse` 等基础设施**继承自 `PanelBase`**，无需重复实现
- 静态解析方法：从 OCR 文本提取结构化数据（正则匹配）

agent 分层：
- `agent/core/` — 基础设施：`PanelBase` 基类 / `ScrollReader` / `idle_checker`
- `agent/panels/` — 各面板读取器（政治/预算/地区/地区面板/生产镜头/tooltip）
- `agent/data/` — 由 `tools/gen/` 生成的查找表（建筑名等）

### 2.3 已有模块

| 模块 | 对应 .gui | 功能 |
|------|-----------|------|
| `agent/panels/tooltip.py` | `tooltip.gui` | 中键点击顶栏图标 → 差异检测定位 tooltip → OCR + `£` 补全 |
| `agent/panels/politics.py` | `politics_panel*.gui` | F1/侧边栏 打开政治面板 → OCR 概览页（政体/合法性/统治者/IG 势力）+ 政府/法律/机构标签页 |
| `agent/panels/budget.py` | `budget_panel.gui` | F2/侧边栏 打开预算面板 → OCR 概览页（收支明细）+ 地区/资产标签页 |
| `agent/panels/state.py` | `custom_tooltip.gui` (FancyTooltip_State) | 中键点击预算面板地区名 → 差异检测定位 tooltip → OCR + 解析（类型/整合/城镇化/GDP/赋税/人口/生活水平/劳动力/特质） |
| `agent/panels/state_panel.py` | `states_panel.gui` / `states_panel_buildings.gui` | 预算面板地区 tab **左键**点地区名 → 打开地区面板（5 tab：概览/建筑/人口/本地价格/信息）→ 建筑 tab → 列表视图 → 滚动逐帧 OCR 读取所有建筑（名称/分类/规模等级/收益）+ fixed_bottom 劳动力汇总 |
| `agent/data/building_names.py` | `localization/simp_chinese/*buildings*.yml` | 由 `tools/gen/gen_building_names.py` 从游戏 localization 提取的 114 个权威建筑中文名，供 OCR 错字模糊规范化（编辑距离匹配） |
| `agent/panels/production_lens.py` | `lens_toolbar.gui` (production_lens) / `map_list_panel.gui` (建造互动) | 底部生产视图镜头按钮 → 4 分类 tab（发展/农业/资源/城镇）→ 选建筑类型 → 左侧「建造互动」面板列出可建造地区（自给农/基建/GDP增速/毛利润）→ 点「+」下达建造 |

### 2.4 坐标缩放

- MaaFramework 截图默认缩放到 1280×720（长边）
- 游戏原生分辨率可能不是 1920×1080（如 1536×864），缩放比例需动态计算
- **不要硬编码 1.5**！用 `agent.core.scroll.get_coord_scale(hwnd)` 获取实际比例
- `.gui` → 截图坐标：÷1.5（设计分辨率 1920×1080 固定）
- 截图 → 原生坐标：×`get_coord_scale(hwnd)`（动态）
- `post_click` / `post_press_key` 由 MaaFramework 内部处理，无需手动转换

### 2.5 滚动区域 hover tooltip 问题

- `SendMessageWithCursorPos` 点击后会恢复鼠标到原位，导致鼠标停在面板内容区
- 滚动 `WM_MOUSEWHEEL` 的 lparam 位置若在列表 item 上，会触发 hover tooltip 卡住滚动
- 解决方案：
  1. `switch_to_tab()` 后调用 `_park_mouse(x, y)` 将鼠标钉在标签按钮上
  2. 滚动前将 `_park_mouse` 移到**滚动条**位置（面板右边缘）
  3. `scroll_pos` 也设为滚动条位置
- `_park_mouse` 使用 `SetCursorPos` + `ClientToScreen` 移动物理鼠标

### 2.6 OCR 放大

- 截图 1280×720 文字太小，PaddleOCR 单字识别率差（言→盲、僚→价）
- `ScrollReader._OCR_SCALE = 2`：OCR 前将图像放大 2 倍
- box 坐标除以 `_OCR_SCALE` 还原到 1280×720 坐标系
- 只影响 OCR，不影响点击坐标

### 2.7 测试脚本

- 放 `tools/test_<module>.py`
- 连接游戏窗口 → 运行功能 → 打印结果
- 需游戏运行且在合适状态（如暂停、在主界面等）

### 2.7.1 面板内 tooltip 捕获（`park_after_click` 模式）

> 预算面板地区名的 `FancyTooltip_State` tooltip 需要特殊处理。

**问题：** `SendMessageWithCursorPos`（`post_click`）点击后会**恢复鼠标到原位**，
导致 hover 状态丢失，tooltip 不显示或一闪即逝。

**解决方案：** `TooltipCapture.capture_at(park_after_click=True)`
1. `post_click(contact=2)` 中键点击（SendMessageWithCursorPos）
2. 立即 `_park_mouse(x, y)` 用 `SetCursorPos` 把鼠标拉回目标位置
3. 等待 5 秒（地区 tooltip 出现较慢）
4. 截图 + 差异检测 + OCR

**关键约束：**
- **不能用 Escape** 关闭 pinned tooltip — 会关闭预算面板！
- `_dismiss_tooltip` 只移开鼠标（`SetCursorPos` + `post_touch_move`），
  不做左键点击（左键点击在后台窗口不可靠）
- 差异检测用**面积最大**的段（`_find_tooltip` 已改为 `max(seg_area)`），
  不用离 anchor_x 最近的段（最近段是地区名高亮，不是 tooltip）
- 特质列表用 x 坐标 > 150 过滤预算面板地区名（x ≈ 48）

### 2.8 `default_block_window` 面板模板（最常见形式）

> 预算面板 `budget_panel.gui` 是 Vic3 最常见的面板形式。
> 后续大多数侧边面板（军事/市场/外交/科技/社会/人口等）都基于此模板，
> 可直接参考 `agent/panels/budget.py` 的实现。

#### 结构（`block_windows.gui` → `default_block_window`）

```
default_block_window (size: 613×0 design)
├── window_header (560×102)          ← 标题 + 返回/关闭按钮
├── fixed_top                        ← 固定区（不随滚动移动）
│   ├── top_illu (560×100)           ← 插画 + 周收支等汇总数据
│   ├── tab_buttons (hbox)           ← 标签页按钮
│   └── spacer (1×10)
├── scrollarea                       ← 可滚动区
│   ├── scrollbar_vertical           ← 右侧滚动条
│   └── scrollwidget
│       └── content_container (540宽) ← 实际内容
└── fixed_bottom                     ← 底部固定区（可选）
```

#### 关键尺寸（design 1920×1080 → 截图 1280×720，÷1.5）

| 部分 | design (native) | 截图 (1280×720) |
|------|-----------------|-----------------|
| `LENS_TOOLBAR_MARGIN_LEFT` | 53 | 35 |
| 面板总宽 `sidepanel_plus_sidebar_size` | 613 | 409 |
| 内容宽 `@panel_width` | 540 | 360 |
| 内容宽 `@panel_width_plus_20` | 560 | 373 |
| Header 高 | 102 | 68 |
| `top_illu` 高 | 100 | 67 |
| Tab 按钮 y | ~155 (design) | ~210 |
| 滚动区起始 y | ~165 (design) | ~220 |
| 滚动条 x | ~595-610 (design) | ~395-408 |
| **滚动条中心** | ~600 (design) | **~400-403** |

#### Agent 实现模板

```python
class XxxPanel:
    VK_FX = 11X  # F1=112, F2=113, ...
    SIDEBAR_KEY = "xxx"  # 对应 SIDEBAR_POSITIONS 的 key

    TAB_POSITIONS: dict[int, tuple[int, int]] = {
        1: (tab1_x, 210),
        2: (tab2_x, 210),
        # ...
    }
    SCROLLBAR_POS = (403, 400)
    PANEL_X = 35
    PANEL_W = 373
    SCROLLAREA_Y = 220
    SCROLLAREA_H = 500

    def open(self, *, method="key"):
        self.ctrl.post_click(283, 205).wait()  # 关闭可能的游戏内菜单
        time.sleep(1.0)
        if method == "sidebar":
            x, y = PoliticsPanel.SIDEBAR_POSITIONS[self.SIDEBAR_KEY]
            self.ctrl.post_click(x, y).wait()
        else:
            self.ctrl.post_press_key(self.VK_FX).wait()
        time.sleep(2.5)
        self.switch_to_tab(1)

    def switch_to_tab(self, tab):
        x, y = self.TAB_POSITIONS[tab]
        self.ctrl.post_click(x, y).wait()
        time.sleep(1.0)
        self._park_mouse(x, y)

    def _park_mouse(self, x, y):
        from agent.scroll import get_coord_scale
        scale = get_coord_scale(self.hwnd)
        pt = wintypes.POINT(int(x * scale), int(y * scale))
        ctypes.windll.user32.ClientToScreen(self.hwnd, ctypes.byref(pt))
        ctypes.windll.user32.SetCursorPos(pt.x, pt.y)

    def read_xxx(self, *, close_after=True, method="key"):
        self.open(method=method)
        self.switch_to_tab(N)
        self._park_mouse(*self.SCROLLBAR_POS)  # 钉在滚动条上
        texts, raw = self.scroll_reader.read_with_scroll(
            roi=(self.PANEL_X, self.SCROLLAREA_Y, self.PANEL_W, self.SCROLLAREA_H),
            scroll_pos=self.SCROLLBAR_POS,
            max_scrolls=8,
        )
        ...
```

#### 标签页按钮 x 坐标计算

`tab_buttons` 是 `hbox`，3 个 tab 等宽（`layoutstretchfactor=1`）：

- 可用宽度 = `@panel_width_plus_20` - margin(3×2) - divider(5×2) = 560-6-10 = 544 (design) → 363 (截图)
- 每个 tab 宽 = 544/3 = 181 (design) → 121 (截图)
- tab 中心 x = 35 + 2 + 3 + n×121 + 60 ≈ 100 + n×121

| Tab | 截图 x |
|-----|--------|
| 1 | ~100 |
| 2 | ~221 |
| 3 | ~342 |

#### 排序按钮（可排序列表通用模式）

`.gui` 中的 `sort_button` 在滚动区顶部，按 `layoutstretchfactor` 分配宽度：
- 点击列头触发 `SortStates('field_name')`
- 排序后列表从顶部开始显示
- Agent 层提供 `sort_by` 参数：点击排序按钮 → `_park_mouse` 回滚动条 → 滚动读取

```python
SORT_BUTTON_POSITIONS: dict[str, tuple[int, int]] = {
    "name":     (col1_x, 230),
    "wages":    (col2_x, 230),
    # ...
}
def sort_by(self, field):
    x, y = self.SORT_BUTTON_POSITIONS[field]
    self.ctrl.post_click(x, y).wait()
    time.sleep(0.5)
    self._park_mouse(*self.SCROLLBAR_POS)
```

#### OCR + 解析模式

1. **固定区**（周收支等汇总）：单次 `_ocr_image(img, roi)` → 正则提取
2. **滚动区**（列表项）：`scroll_reader.read_with_scroll(roi, scroll_pos, max_scrolls)` → 位置配对解析
3. **行项配对**：名称在左（x<200）、金额在右（x>250），按 y 最近匹配
4. **区域分类**：用 `国家收入`/`国家支出` 等 section header 切分
5. **模糊匹配**：法律组名等已知集合用容错匹配（允许 1 字 OCR 错误）

### 2.9 地区面板建筑列表（`states_panel.gui` / `agent/panels/state_panel.py`）

> 从预算面板地区 tab **左键**点地区名 → `OpenStatePanel`（budget_panel.gui:1141）
> → 打开 `states_panel`（`default_block_window_two_lines`，5 tab）。

#### 关键坐标（截图 1280×720，经 `tools/diag_state_panel.py` 校验）

- **5 个 tab**（y≈139）：概览76 / 建筑150 / 人口222 / 本地价格295 / 信息366
  - 注意：`states_panel` 的 `fixed_top` **只有 tab_buttons（无 budget 的 top_illu）**，
    故 tab 比 budget 面板更靠上（y139 vs y210）
- **grid/list 视图切换按钮** (389,167)：在"城镇建筑"section header 右侧
  （`parentanchor=right|vcenter, position={-10 0}`），OCR 易把图标误识成"日"/""
- **滚动条** `SCROLLBAR_POS=(403,400)`：与 budget 同一通用位置（共享 block_windows.gui 模板）
- **fixed_bottom**（劳动力汇总，不随滚动）：求职者/自给农/失业/资质，y≈655

#### 列表视图行结构

- 建筑名左列 x≈70，规模/等级右列 x≈215（如 "0/3"、"15"），收益更右 x>250（如 "8.4"、"-8.23"）
- section header（资源/农业/开发/城镇建筑）居中 x≈195-210
- **grid vs list 判据**：grid 是 4 列，同 y 出现多列建筑名（第二列 x≈159）；
  list 单列。`_is_grid_view` 检测滚动区内 x∈[150,185] 有文本则为 grid。
  已是列表视图则 `ensure_list_view` 不切换。

#### 滚动读取的两个关键坑（本次踩过）

1. **滚动必须 park 到 `SCROLLBAR_POS`(403,400) 滚动条，不能 park 到内容区**！
   - `post_mouse_wheel`/`post_scroll` **不移动物理光标**，引擎按**物理光标**做命中测试
   - park 到内容区 (200,400) 滚动 → hover 在建筑项上 → 弹 `FancyTooltip_Building`，
     tooltip 里的国家信息（如"希提（受保护国）21.2M""立宪君主国""天主教"）
     会覆盖 OCR ROI 被误当成建筑名 → 列表混入大量垃圾条目
   - park 到滚动条（面板右边缘空白）hover 不弹 tooltip，干净滚动
   - **不要用裸 `PostMessageW(WM_MOUSEWHEEL)`**——本次实测在后台窗口完全无效；
     用 `agent.scroll.post_mouse_wheel`（与 budget 同 proven 路径）

2. **首帧丢失 + 跨帧字段补全**：
   - 进入建筑 tab 时鼠标 hover 第一个建筑会弹 tooltip 遮挡顶部行（城镇中心/庄园宅邸丢失）
     → 切列表视图后**多次 `_park_mouse(SCROLLBAR_POS)` + 等待**清 tooltip 再开始读
   - 建筑名与数值可能分属不同帧（名字在帧底、数值滚动后才进 ROI）
     → 用建筑名作去重 key，**跨帧补全**缺失的 size/earnings/category
   - **不要用 `ScrollReader.read_with_scroll`**：其去重键 `(text, x//50)` 会把
     列表里大量重复的 `0/5` 误去重；改为自写滚动循环 + 逐帧 `_parse_frame` 配对

#### OCR 错字规范化（`agent/data/building_names.py`）

- 从 `localization/simp_chinese/*buildings*.yml` 提取 114 个权威建筑名
  （`tools/gen_building_names.py`，正则 `building_xxx: "中文名"`，UTF-8-BOM）
- `_normalize_building_name`：OCR 名不在权威表则用**编辑距离**找最近者
  （阈值 ≤2 且 ≤名长 1/3），修正"自给衣场→自给农场""加啡种植园→咖啡种植园""发电→发电厂"
- 规范化后撞名正好实现跨帧去重（OCR 变体归并到同一权威名）

### 2.10 生产视图镜头与建造互动（`lens_toolbar.gui` / `agent/panels/production_lens.py`）

> 底部 4 个视图按钮（生产/政治/外交/军事 = production/political/diplomatic/military lens）。
> 本模块适配**生产镜头**，用于在指定地区下达建造。

#### 流程

```
底部生产按钮 (563,690)        ← lens_toolbar.gui production_lens
   ↓ 点击（toggle，open() 会先 is_open() 判断）
4 分类 tab (y≈592)            ← LensToolbar.GetTabs
   发展(423) 农业(571) 资源(716) 城镇(862)
   ↓ switch_tab(tab)
建筑选项行 (icon y≈620, 文字 y≈651)
   ↓ OCR OPTION_SCAN_ROI 找建筑名 → 点 icon 中心
   ↓ select_building(name) 验证「建造互动」面板弹出（重试 3 次）
左侧「建造互动」面板 (mm_construction_interaction)
   标题 y≈78 / 子标题 y≈112 / 建造力 y≈131
   过滤器 y≈162 / 列标题 y≈185（地区/自给农/基建/GDP增速/毛利润）
   地区行 y≈211 起，行高 ≈27px，可滚动
   ↓ read_states() 滚动逐帧 OCR + 模糊去重
   ↓ add_to_state(name) 找行 → 点「+」(x=390, row_y) 下达建造
```

#### 关键坐标（截图 1280×720，经 `tools/diag_production_lens.py` 校验）

| 元素 | 坐标 |
|------|------|
| 生产镜头按钮 | (563, 690) |
| Tab 行 y | 592 |
| 发展/农业/资源/城镇 tab x | 423 / 571 / 716 / 862 |
| 建筑选项 icon y | 620（文字 y≈651） |
| 建造互动标题 y | 78 |
| 列标题行 y | 185 |
| 行起始 y / 行高 | 211 / 27 |
| 地区名列 x 范围 | 35-120 |
| 自给农/基建/GDP/毛利润 列 x | 197 / 245 / 291 / 339 |
| 「+」按钮 x | 390 |
| 滚动条 | (403, 400) |
| OCR 扫描 LIST_ROI | (35, 185, 373, 430) |

#### 关键坑（本次踩过）

1. **镜头按钮是 toggle**：`open()` 必须先 `is_open()` 判断（OCR tab 文字行），
   否则重复点击会关闭镜头。点击后验证菜单展开，失败重试 3 次。
2. **选中建筑后面板弹出有时序延迟**：`select_building` 点击 icon 后
   `_interaction_panel_open()` 检测「建造互动」标题，未弹出则重试。
3. **「+」按钮 x 需偏右**：diag 显示 "+" 在 x≈381，但实际可点击中心在 x=390
   （icon 内部偏移），太左会点空。
4. **滚动条 x 需偏右**：用 (403, 400) 而非 (395, 400)，停在滚动条空白区
   避免 hover 列表 item 触发 tooltip（与 state_panel 同一坑）。
5. **跨帧去重**：地区名 OCR 有尾点变体（"法兰西网" vs "法兰西网."），
   用编辑距离 ≤2 模糊合并；自给农列用正则 `^[+-]?[\d.]+[KMB]?[√X]?$`
   过滤 hover tooltip 垃圾行（如"二西出"自给农="420n"不匹配数值格式）。
6. **建造验证**：建筑等级列（`BUILDING_SIZE` = `A+X`，A=已建等级、X=队列数）
   在 x≈129。`add_to_state(verify=True)` 点击「+」前记录 `A+X`，点击后
   重新 OCR 同行，确认 X 递增（`_level_queue_increased` 解析前后值比较）。
7. **滚动效率**：每次滚动 5 格（`notches=5`）而非 3 格，减少帧数提高效率。
