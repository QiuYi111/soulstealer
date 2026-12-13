<div align="center">
  <img src="web/assets/icon.svg" alt="Soulstealer: 1768" width="96" />
  <h1>Soulstealer: 1768 (《叫魂 · 乾隆三十三年》)</h1>
  <p><strong>An unscripted 1768 historical political experiment: you sit on the throne, facing only the "truth" manufactured by your own bureaucracy.</strong></p>
  <p><a href="./README.md">简体中文</a> | English</p>
</div>

---

### An Unscripted Crisis of Empire

In the fifth lunar month of 1768, the Qing Empire appears peaceful on the surface—yet your desk in the Hall of Mental Cultivation tells a very different story.

The Governor of Zhejiang privately reports that a minor bridge-building rumor in Deqing has been swiftly settled. The very same day, express couriers from Shandong and Jiangsu arrive claiming wandering monks are clipping queues and stealing souls—and all clues point back to Zhejiang. Meanwhile, your commander Mingrui has fallen in Burma, war expenses are draining the treasury, and unrest is simmering along the Grand Canal.

You play as **Emperor Qianlong**. There are no approval bars, no pre-written branching trees, and no omniscient view. Everything happening beyond your palace walls is driven in real time by an unseen world engine: **Tianyi (Providence / 天意)**.

---

### What Makes This Game Different

#### 1. Tianyi: An Unscripted World Engine
Instead of fixed story branches, an unseen arbiter—**Tianyi**—continuously simulates and judges the empire's reality behind the scenes.
- Every vermilion rescript you write, every court debate, every local cover-up or torture session, and even regional rains or droughts are weighed by Tianyi to produce real, cascading consequences.
- During active play, **the Emperor can never see Tianyi**. Only after you conclude the campaign can you open the complete **Tianyi Ledger (`《天意簿》`)** and witness every hidden truth you missed.

#### 2. The Lie-Manufacturing Bureaucracy
You do not see reality; you see the distorted reflection your officials want you to see.
- 15 historically grounded Qing officials—from Grand Councilors Fuheng and Liu Tongxun to provincial governors and county magistrates—act with independent memories and political survival instincts.
- When scolded, they don't simply roll over and apologize: they cite Qing law, warn you of Grand Canal disruption, shift blame across provinces, or sacrifice subordinates to save their own necks.

#### 3. Freeform Imperial Decrees & Real Imperial Scale
Write whatever rescript you want, forward one governor's secret memorial to his rival for confrontation, spend scarce **Secret Audit** tokens to crack open local jailhouse confessions, or summon ministers into the **Grand Court**.
- Capital ministers answer daily; provincial dispatches travel across real historical *Da Qing Huidian* post-road distances and weather delays, taking 10 to 20+ days round-trip while officials act on the ground before reporting back.

---

### Screenshots

| Title Screen | Hall of Mental Cultivation · Memorials & Secret Audits |
| :---: | :---: |
| ![Title Screen](docs/screenshots/01-title.png) | ![Imperial Desk](docs/screenshots/02-desk-memorial.png) |
| **Imperial Map · Provinces & Officials** | **Grand Court · Live Ministerial Audiences** |
| ![Empire Map](docs/screenshots/03-empire-map.png) | ![Court Hall](docs/screenshots/04-court-hall.png) |
| **Ministry Resumes · No Omniscient Spoilers** | **Post-Game Reveal · Full Tianyi Ledger** |
| ![Official Dossier](docs/screenshots/05-official-dossier.png) | ![Tianyi Reveal](docs/screenshots/06-tianyi-reveal.png) |

---

### How to Play

1. **Download the Desktop App**:
   - **Windows**: `叫魂 1.0.0.exe` (portable, double-click to play) or `叫魂 Setup 1.0.0.exe` (installer).
   - **macOS**: `叫魂-1.0.0-arm64.dmg`.
2. **Connect Your Own LLM (Optional)**:
   - Open **System Settings** in-game to configure any **OpenAI-compatible** or **Anthropic** endpoint and API key (stored strictly locally on your machine; never bundled). Playable offline with the built-in simulation fallback too.

---

<details>
<summary>For Developers</summary>

```bash
git clone https://github.com/QiuYi111/soulstealer.git
cd soulstealer
uv sync

# Run local web server at http://127.0.0.1:8765
PYTHONPATH=. uv run uvicorn app.web_server:app --host 127.0.0.1 --port 8765

# Run lint & tests
uv run ruff check internal/engine app tests/test_engine.py
uv run pytest tests/test_engine.py -v

# Build desktop bundles
bash scripts/build_desktop.sh     # macOS (.dmg / .zip)
./scripts/build_desktop.ps1       # Windows (.exe)
```

</details>
