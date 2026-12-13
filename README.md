<div align="center">
  <img src="web/assets/icon.svg" alt="叫魂 · 乾隆三十三年" width="96" />
  <h1>《叫魂 · 乾隆三十三年》 / Soulstealer: 1768</h1>
  <p><strong>一场基于 1768 年清代政治悬疑与历史社会学的多 Agent 模拟游戏</strong></p>
  <p>
    <a href="#简体中文">简体中文</a> · <a href="#english">English</a>
  </p>
  <p>
    <img src="https://img.shields.io/badge/Python-3.11%2B-blue.svg" alt="Python 3.11+" />
    <img src="https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLite%20FTS5-009688.svg" alt="FastAPI + SQLite FTS5" />
    <img src="https://img.shields.io/badge/Desktop-Electron%20(macOS%20%26%20Windows)-47848F.svg" alt="Electron macOS & Windows" />
    <img src="https://img.shields.io/badge/LLM-OpenAI%20%26%20Anthropic%20Compatible-8B1E18.svg" alt="OpenAI & Anthropic Compatible" />
  </p>
</div>

---

<a id="简体中文"></a>

## 简体中文

### 游戏简介

公元 1768 年（乾隆三十三年）春夏之交，大清帝国表面盛世充盈，实则暗流涌动：浙江湖州德清县一桩因修桥工价引发的「剪辫叫魂」口角诬告，顺着京杭大运河一路北上，演变为席卷江南、山东乃至京师的妖术大恐慌；与此同时，南征缅甸前线明瑞败殁，滇西军需协饷日糜万金，两淮盐引积弊隐现。

你将扮演居于养心殿的**乾隆皇帝**：你并不拥有上帝视角，只能透过各地督抚知县的**明发奏折与密折**、耗费**密查令**调阅的基层原案、以及**乾清宫朝堂**上的群臣奏对，在信息扭曲、官场甩锅与酷刑逼供的迷雾中抽丝剥茧，运筹天下。

---

### 实机画面一览

| 开屏主界面 · 朱砂印信 | 养心殿御案 · 横排/竖排奏折阅览与朱批 |
| :---: | :---: |
| ![开屏主界面](docs/screenshots/01-title.png) | ![养心殿御案](docs/screenshots/02-desk-memorial.png) |
| **大清舆图 · 省域风土、县级子图钉与驻地臣僚** | **乾清宫朝堂 · 京官直召、外省驿程传旨与 `@` 点名奏对** |
| ![大清舆图](docs/screenshots/03-empire-map.png) | ![乾清宫朝堂](docs/screenshots/04-court-hall.png) |
| **防全知信息防火墙 · 吏部履历档与官制统属** | **大案定谳 · 结局后翻阅《天意簿》全卷还原历史真相** |
| ![吏部履历档](docs/screenshots/05-official-dossier.png) | ![天意簿复盘](docs/screenshots/06-tianyi-reveal.png) |

---

### 核心特色与机制

1. **《天意簿》事件总线引擎（SQLite + FTS5）**
   - 取消生硬标量数值，由《天意簿》统一记录并裁决天下大事、民间谣言、官员私下地面行动与物理世界约束。
   - **史实驿传与时间周期**：依据《大清会典》京师至各省驿站里数（如直隶保定 330 里、山东 930 里、江苏 2400 里、浙江 3100 里、云南 6200 里）、驿马加急速度、地方查办耗时及省域天时阻滞自动推算往返周期；京官可日奏，外省督抚则按实际驿程合并办差、批量回奏，杜绝“光速回信”与空洞“滑跪”。
   - **三层物理与制度约束**：时间随御案推进与「越五日」自动流转；户部库银与六省库银、仓粮、兵备、驿路受事件实时影响；违背 1768 年清代政治制度边界的指令将被《天意簿》驳回并引发朝野震荡。

2. **严密的信息防火墙（拒绝皇帝全知全能）**
   - **皇帝视角**：局中仅能查看《大清一统志》风土方志、吏部客观履历档、官制统属与公事渊源、朝廷公开实录，以及通过**密查令**或**抄发对质**揭开的局部真相。
   - **15 位历史官员独立上下文**：涵盖傅恒、刘统勋、赵佑、永德、彰宝、富尼汉、高晋、阿里衮、定长、方观承、尤拔世及四省要县知县；满汉「奴才 / 微臣」称谓严格区分，每人皆有独立生平、私密心机与不对称记忆。

3. **养心殿御案 & 乾清宫朝堂**
   - **文白双版 · 横竖随心**：所有奏折与推演均支持「白话 / 文言」及「横排 / 竖排」即时切换。
   - **朝堂仪制与点名奏对**：在京大臣即刻入殿，外省督抚需按驿程「传旨进京」；支持 `@姓名` 精准点名与「引用」前文，退朝圣裁同步写入《天意簿》影响天下大局。

4. **大案定谳 & 结局后翻阅《天意簿》**
   - 结案时由大模型依据整局《天意簿》实录实时撰写史官判词，并正式解锁 **「翻阅《天意簿》」**，全卷公开各省真实民情、钱粮底盘、未上奏的隐秘事件与每位官员的私下盘算。

---

### 桌面端使用与 API 配置

- **开箱即用（Electron 桌面端）**：支持打包为 macOS `.dmg` 与 Windows `.exe`（含免安装便携版与安装版）。
- **双协议大模型配置**：点击开屏或菜单中的 **系统设置**，可自由填入自己的 **OpenAI 兼容接口** 或 **Anthropic 接口**（Base URL、API Key、模型名，凭据仅保存在玩家本地用户目录，绝不随安装包分发）。未配置 Key 时会自动运行内置智能推演模式（`SmartMockLLM`）。

---

### 从源码运行与打包

环境要求：Python `3.11+`、[uv](https://github.com/astral-sh/uv)、Node.js `20+`（仅桌面打包需要）。

```bash
# 1. 克隆仓库并安装 Python 依赖
git clone https://github.com/QiuYi111/soulstealer.git
cd soulstealer
uv sync

# 2. 启动本地 Web 服务（默认端口 8765）
PYTHONPATH=. uv run uvicorn app.web_server:app --host 127.0.0.1 --port 8765
# 浏览器打开 http://127.0.0.1:8765 即可游玩

# 3. 运行自动化测试与代码检查
uv run ruff check internal/engine app tests/test_engine.py
uv run pytest tests/test_engine.py -v
```

#### 打包独立桌面应用

```bash
# macOS (.dmg / .zip -> electron/dist/)
bash scripts/build_desktop.sh

# Windows (.exe -> electron/dist/)
./scripts/build_desktop.ps1
```

---

### 项目结构

```text
soulstealer/
├── app/
│   ├── web_server.py        # FastAPI 服务、SSE 实时推送与全部御案/朝堂/档案接口
│   └── desktop_entry.py     # PyInstaller 独立桌面后端入口
├── internal/engine/
│   ├── models.py            # 领域模型与清代驿传周期物理公式
│   ├── simulator.py         # 核心状态机、驿递调度、防全知档案与《天意簿》复盘
│   ├── context_manager.py   # 四层隔离上下文装配（L0-L3）
│   ├── tianyi.py            # 《天意簿》大模型裁决与大案定谳判词生成
│   ├── tianyi_store.py      # SQLite + FTS5 持久化与天气驿路延误计算
│   ├── llm_async.py         # OpenAI / Anthropic 异步双协议客户端
│   └── mock_llm.py          # 离线智能推演兜底引擎
├── data/
│   ├── world_1768.json      # 1768 年 15 位官员、6 省、10 县史料矩阵
│   └── history_archive.db   # 清史馆史料检索库（SQLite）
├── web/                     # 宋清雕版典籍风前端界面（HTML/CSS/JS + SVG 资产）
├── electron/                # Electron 桌面外壳与图标资源
└── tests/test_engine.py     # 端到端引擎、防火墙与接口测试套件
```

---

<a id="english"></a>

## English

### Overview

**Soulstealer: 1768** (*叫魂 · 乾隆三十三年*) is a historical political-suspense and multi-agent simulation game set during the 1768 Qing Dynasty "Queue-Clipping Sorcery" panic.

Playing as **Emperor Qianlong** inside the Hall of Mental Cultivation, you do **not** have omniscient vision. Instead, you govern a vast empire through filtered memorials, secret investigations, and Grand Court audiences—while 15 historically grounded Qing officials pursue their own careers, conceal local blunders, shift blame across provinces, and react to your edicts in real time.

### Key Features

- **Tianyi Event-Bus Engine (SQLite + FTS5)**: Replaces brittle scalar game stats with an LLM-adjudicated ledger (`《天意簿》`) coupled with physical constraints:
  - **Historical Qing Postal-Road Timing**: Round-trip delays between Beijing and each province are dynamically computed from *Da Qing Huidian* post-road distances (e.g., Zhili 330 *li*, Shandong 930 *li*, Jiangsu 2,400 *li*, Zhejiang 3,100 *li*, Yunnan 6,200 *li*), courier urgency, local investigation time, and weather conditions. Capital officials can report daily; provincial governors batch their actions over real travel cycles instead of replying instantaneously with empty apologies.
  - **1768 Fiscal & Institutional Boundaries**: Tracks Imperial Treasury silver, provincial silver/grain/garrison reserves, and rejects anachronistic edicts that violate Qing institutional reality.
- **Strict Emperor Anti-Omniscience Firewall**: During active play, the Emperor only sees official Ministry of Personnel resumes (`吏部履历档`), *Da Qing Yitongzhi* gazetteers, formal chains of command, and submitted memorials—never officials' hidden scheming or un-memorialized local cover-ups.
- **Bilingual Text Modes & Court Audiences**: Instant toggle between **Vernacular Chinese / Classical Qing Chancery** and **Horizontal / Vertical** scroll reading. Summon in-capital ministers immediately or dispatch edicts to recall provincial governors across real travel days, with `@mention` routing and turn quoting.
- **Post-Game Truth Reveal**: Concluding the campaign generates a verdict directly from the full Tianyi ledger and unlocks **翻阅《天意簿》**, exposing every hidden action, secret thought, and ground-truth provincial state.
- **Desktop Ready (macOS & Windows)**: Built with Electron + PyInstaller, featuring in-app **System Settings** for any **OpenAI-compatible** or **Anthropic** endpoint (with automatic offline `SmartMockLLM` fallback when no key is set).

### Quick Start

```bash
git clone https://github.com/QiuYi111/soulstealer.git
cd soulstealer
uv sync

# Run web server locally at http://127.0.0.1:8765
PYTHONPATH=. uv run uvicorn app.web_server:app --host 127.0.0.1 --port 8765

# Run lint & test suite
uv run ruff check internal/engine app tests/test_engine.py
uv run pytest tests/test_engine.py -v
```

### Desktop Packaging

```bash
# macOS (.dmg / .zip)
bash scripts/build_desktop.sh

# Windows (.exe)
./scripts/build_desktop.ps1
```
