# MaaVic3

> A Victoria 3 automation assistant built on [MaaFramework](https://github.com/MaaXYZ/MaaFramework).
> Game state is obtained purely via CV (TemplateMatch / FeatureMatch / ColorMatch + OCR); memory reading is
> **not** used. A Python Agent drives complex decision-making.

![Python](https://img.shields.io/badge/Python-3.13+-blue?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows-blueviolet)
![Game](https://img.shields.io/badge/Victoria%203-1.13.x-9b59b6)
![License](https://img.shields.io/badge/License-AGPL--3.0--only-red)

English | [简体中文](./README.md)

---

## Features

Reading / interaction capabilities implemented so far (one module per panel in `agent/panels/`):

| Module | Entry | Capability |
|--------|-------|------------|
| Top bar | OCR of fixed ROI | 12 values: bureaucracy / authority / influence / supply ships / money + GDP / literacy / SoL / population / radicals / loyalists / infamy |
| Politics (F1) | `politics.py` | Overview (government / legitimacy / ruler / IG clout) + Government / Laws / Institutions tabs |
| Budget (F2) | `budget.py` | Overview revenue/expense + States tab (sortable) + Assets tab (gold reserves / investment pool / credit) |
| State tooltip | `state.py` | Middle-click state name → diff-detect tooltip → parse (type / incorporation / urbanization / GDP / tax / pop / SoL / workforce / traits) |
| State panel buildings | `state_panel.py` | State panel Buildings tab → scroll frame-by-frame OCR of all buildings (name / category / scale level / earnings) + workforce summary |
| Production lens / construction | `production_lens.py` | Bottom production lens → 4 category tabs → pick building → construction-interaction panel → click "+" to queue (verified) |
| Tooltip capture | `tooltip.py` | Middle-click hover → diff detection → OCR + `£` money-symbol normalization |
| Default-state detector | `idle_checker.py` | Single full-screen OCR to tell whether the main map is shown (no panel, not the pause menu) |

> Decision/automation loops are still iterative; the current layer is mainly "state reading".

---

## Quick start

### Requirements

- Windows 10/11 (the game is Win32-native)
- Python 3.13+ (3.13.x verified; 3.14 also fine)
- Victoria 3 launched and visible in a window (**do not minimize**, screenshots would fail)
- Game version 1.13.x; native resolution preferably 1920×1080 (the tool scales internally)

### Install

```powershell
git clone https://github.com/LingZichao/MaaVic3.git
cd MaaVic3
pip install -r requirements.txt
```

### Run examples

```powershell
# Verify the MaaFramework screencap/click chain on Vic3
python tools/tools_root/verify_env.py

# Read the budget panel (load a save first, pausing recommended)
python tools/tests/test_budget.py

# Read the politics panel
python tools/tests/test_politics.py

# Read a state's building list (open budget → States tab first)
python tools/tests/test_state_panel.py

# Queue a construction via the production lens
python tools/tests/test_production_lens.py
```

> The secondary top-bar row (GDP/literacy/...) is hidden by default and needs hovering the top bar; see `tools/tests/test_ocr.py`.
> All test scripts share the connection boilerplate via `tools/_harness.py`.

---

## Project layout

```
MaaVic3/
├── assets/
│   ├── interface.json           # ProjectInterface declaration (entry point)
│   ├── interface_zh.json        # Chinese localization
│   └── resource/                # resource bundle
│       ├── pipeline/            # task pipelines (JSON, recursive)
│       ├── image/               # template / feature images
│       └── model/ocr/           # PaddleOCR ppocr_v4 zh_cn
├── agent/
│   ├── core/                    # infra: PanelBase / ScrollReader / idle_checker
│   ├── panels/                  # per-panel readers (politics / budget / state / ...)
│   └── data/                    # generated data tables (building_names, ...)
├── tools/
│   ├── _harness.py              # shared game-connection + tasker setup
│   ├── tests/                   # functional test scripts
│   ├── diag/                    # diagnostic / debug / stress scripts
│   ├── gen/                     # resource generators (building_names / debug imgs)
│   └── tools_root/              # general utilities (verify_env, ...)
├── .github/workflows/           # CI (ruff + JSON validation) / Release packaging
├── AGENTS.md                    # ★ the authoritative developer guide
├── PLAN.md                      # early dev plan (archived, see top note)
├── pyproject.toml              # tool config (ruff / isort / line-length 100)
├── requirements.txt             # runtime deps
└── README.md / README_en.md
```

---

## How it works

1. **Screenshot**: MaaFramework scales the long edge to **1280×720** (`FramePool | PrintWindow`, background-capable); every pipeline ROI is in that coordinate system.
2. **State acquisition**: pure CV — OCR (PaddleOCR zh_cn) reads numbers, TemplateMatch/FeatureMatch/ColorMatch locates UI. Images are upscaled 2× before OCR to improve small-text recall.
3. **Scrolling**: `post_mouse_wheel` sends `WM_MOUSEWHEEL`; the physical cursor must first be parked on the scrollbar `(403, 400)` to avoid hover tooltips covering the ROI.
4. **Input**: `SendMessageWithCursorPos` (mouse) / `PostMessage` (keyboard) execute in the background, briefly grabbing the cursor.
5. **Decision**: the Python Agent parses OCR → structured dataclasses → schedules subsequent clicks.

See the "From .gui to ROI" section in [AGENTS.md](./AGENTS.md).

---

## Development guide

Please read [AGENTS.md](./AGENTS.md) first — it is the **single authoritative developer guide** covering:

- Victoria 3 `.gui` syntax and coordinate derivation
- Shortcut keys → scancode → Windows VK-code mapping
- screenshot-check / OCR-verify / ROI fine-tune workflow
- per-panel coordinate cheat sheets, scrollbar pitfalls, OCR-error normalization, etc.

### Script categories

| Dir | Purpose |
|-----|---------|
| `tools/tests/` | functional verification (game must be running), `test_<module>.py` |
| `tools/diag/` | one-off diagnostics / screenshot analysis, `diag_*` / `debug_*` / `stress_*` |
| `tools/gen/` | generators whose output is committed to `agent/data/` or `assets/resource/` |
| `tools/tools_root/` | unclassified utilities (e.g. `verify_env.py`) |

### Code style

- Line length 100, UTF-8, LF, 4-space indent (JSON also 4-space).
- One file per panel in `agent/panels/`: a `@dataclass` result class + a panel class + static parsers.
- Panel readers inherit `agent.core.PanelBase` to reuse `_park_mouse` / `switch_to_tab` / `_ocr_task`.
- New pipeline JSON must set `"order_by": "Vertical"`; agents fall back to sorting by `(y, x)`.

---

## Compatibility notes

- **Game version**: 1.13.8. Vic3 updates may change `.gui` layout; ROIs must be re-verified.
- **Resolution assumption**: design 1920×1080 → screenshot 1280×720, fixed ÷1.5 internally; other ratios need recompute.
- **Background operation**: the window cannot be minimized; if the game runs as admin, the tool must too.
- **OCR limits**: symbols like `£` are absent from `keys.txt` and are restored in the agent (`_normalize_money_text`).

---

## Acknowledgements

- [MaaFramework](https://github.com/MaaXYZ/MaaFramework) — image-recognition black-box automation framework
- [MaaCommonAssets](https://github.com/MaaXYZ/MaaCommonAssets) — shared assets such as OCR models
- [M9A](https://github.com/MAA1999/M9A) — reference for project structure / workflows
- [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) — ppocr_v4 zh_cn engine

---

## License

Licensed under the [GNU Affero General Public License v3.0](./LICENSE) (AGPL-3.0-only), consistent with the MAA ecosystem.