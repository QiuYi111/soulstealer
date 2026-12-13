<div align="center">
  <img src="web/assets/icon.svg" alt="Soulstealer: 1768" width="96" />
  <h1>Soulstealer: 1768 (《叫魂 · 乾隆三十三年》)</h1>
  <p><strong>An unscripted historical-sociological experiment: power presses downward, officials shift blame, and prisoners fabricate confessions under torture—while you sit on the throne facing only the "truth" your bureaucracy chooses to show you.</strong></p>
  <p><a href="./README.md">简体中文</a> | English</p>
</div>

---

### 1768: The Anatomy of a Panic

In the fifth lunar month of 1768, the Qing Empire stands at the peak of its prosperity—yet beneath the surface, fear is spreading like wildfire.

A minor wage dispute over a bridge repair in Deqing County, Zhejiang, mutates along the Grand Canal into a ten-province sorcery panic over "queue-clipping and soul-stealing." While Zhejiang's governor insists all is calm, express couriers from Shandong and Jiangsu report capturing wandering monks who implicate Zhejiang. Meanwhile, your top commander Mingrui has fallen in Burma, war expenses are bleeding the treasury, and salt-monopoly scandals simmer in Yangzhou.

You play as **Emperor Qianlong**. There are no approval bars, no pre-written branching trees, and no omniscient view. Every line you read has been filtered, polished, or falsified by the imperial bureaucracy.

---

### Core Experience

#### 1. "Tianyi" (Providence): An Unscripted World Engine
Instead of scripted story branches, an unseen arbiter—**Tianyi (`天意`)**—continuously simulates and judges the empire's reality behind the scenes:
- **Real Cause & Effect**: Every vermilion rescript you write, every court debate, every local torture session or cover-up, and even regional rains or droughts enter the **Tianyi Ledger (`《天意簿》`)**, where Tianyi adjudicates cascading consequences against 1768 historical and physical constraints.
- **Freeform Imperial Decrees**: There are no fixed multiple-choice buttons. Write whatever edict you wish; even an anachronistic or reckless order triggers genuine systemic pushback.
- **Blind During Reign, Revealed at the End**: While ruling, the Emperor can never see Tianyi. Only after you conclude the campaign can you open the complete **Tianyi Ledger** and witness everything that truly transpired beyond the palace walls.

#### 2. The Lie-Manufacturing Bureaucracy
Under political pressure, the imperial apparatus turns into a cold, self-preserving lie factory:
- **Strict Information Fog**: You never see officials' hidden fears or private scheming. Public memorials are visible across provinces, while secret memorials conceal excuses and blame-shifting.
- **Interrogate the Gaps**: Forward one governor's secret memorial to a rival province for **cross-examination**, or spend scarce **Secret Audit** tokens to crack open raw local jailhouse transcripts and catch officials lying between the lines.

#### 3. 15 Living Historical Officials & Empire-Wide Scale
- **Bureaucrats Who Push Back**: 15 historically grounded officials—including Grand Councilors Fuheng and Liu Tongxun, provincial governors, and county magistrates—act with independent memories and career instincts. Scolding them won't make them blindly grovel: they cite Qing law, warn of Grand Canal disruption, blame neighboring provinces, or sacrifice county magistrates to save themselves.
- **Historical Postal-Road Timing**: Capital ministers can answer daily in the Grand Court, whereas dispatches to Zhejiang, Jiangsu, Shandong, or Yunnan travel across real *Da Qing Huidian* distances and weather delays, taking 10 to 20+ days round-trip while officials act locally before reporting back.

#### 4. Grand Court Audiences & Post-Game Verdict
- **Hall of Supreme Harmony / Qianqing Palace**: Summon capital ministers immediately or recall provincial governors across real travel days; `@mention` officials in court to interrogate, reward, reprimand, or dismiss them.
- **Vernacular / Classical & Horizontal / Vertical**: Switch reading style and scroll orientation anytime.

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

### Play Now

1. **Download the Desktop App**:
   - **Windows**: `叫魂 1.0.0.exe` (portable, double-click to play) or `叫魂 Setup 1.0.0.exe` (installer).
   - **macOS**: `叫魂-1.0.0-arm64.dmg`.
2. **Connect Your Own AI (Optional)**:
   - Open **System Settings** in-game to plug in any **OpenAI-compatible** or **Anthropic** endpoint and API key (stored strictly locally on your machine; never bundled). Playable offline without a key too.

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
