"""Build lightweight SQLite history archive and 1768 monthly chronicle from ref/."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Dict, List


REF_DIR = Path("ref")
CHRONICLE_PATH = Path("data/chronicle_1768.json")
DB_PATH = Path("data/history_archive.db")

ARCHIVE_KEYWORDS = [
    "叫魂", "割辫", "剪辫", "邪术", "妖术", "德清", "湖州", "仁和", "苏州", "杭州",
    "永德", "彰宝", "富尼汉", "傅恒", "刘统勋", "阮呈麟",
    "雨泽", "旱", "水灾", "蝗", "赈", "米价", "漕运", "运河",
    "夹棍", "刑讯", "诬告", "保甲", "英吉利", "西洋", "缅甸", "军机处",
]


def _slice_qingshilu_1768(text: str, start_vol: str = "卷之八百十", end_vol: str = "卷之八百二十六") -> str:
    """Locate the actual body text of Qianlong Year 33 (skipping the front Table of Contents)."""
    body_offset = 100_000 if len(text) > 100_000 else 0
    m_start = re.search(rf"大清高宗[^\n]*实录{start_vol}\s*\n", text[body_offset:])
    if not m_start:
        return ""
    start_idx = body_offset + m_start.start()
    m_end = re.search(rf"大清高宗[^\n]*实录{end_vol}\s*\n", text[start_idx:])
    end_idx = start_idx + m_end.start() if m_end else start_idx + 900_000
    return text[start_idx:end_idx]


def build_1768_chronicle(shilu_path: Path) -> Dict[str, List[str]]:
    """Extract 1768 (乾隆三十三年) monthly entries from Qingshilu."""
    months = ["五月", "闰五月", "六月", "七月", "八月", "九月", "十月"]
    chronicle: Dict[str, List[str]] = {m: [] for m in months}
    if not shilu_path.exists():
        return chronicle

    text = shilu_path.read_text(encoding="utf-8", errors="ignore")
    window = _slice_qingshilu_1768(text, start_vol="卷之八百十", end_vol="卷之八百二十六")
    if not window:
        return chronicle
    entries = window.split("○")

    cur_month = "五月"
    for raw in entries:
        cleaned = re.sub(r"\s+", " ", raw).strip()
        if len(cleaned) < 25:
            continue
        for m in months:
            if m in cleaned[:40]:
                cur_month = m
                break
        if any(k in cleaned for k in ("雨", "旱", "水", "灾", "赈", "米", "割辫", "叫魂", "缅", "永德", "彰宝", "富尼汉")):
            if len(chronicle[cur_month]) < 8:
                chronicle[cur_month].append(cleaned[:220])
    return chronicle


def build_sqlite_archive(db_path: Path) -> int:
    """Index high-signal historical passages from all ref/*.txt into SQLite."""
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE passages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            keywords TEXT NOT NULL,
            content TEXT NOT NULL
        )
        """
    )

    inserted = 0
    if REF_DIR.exists():
        for txt_path in sorted(REF_DIR.glob("*.txt")):
            text = txt_path.read_text(encoding="utf-8", errors="ignore")
            if "高宗纯皇帝实录" in txt_path.name:
                sliced = _slice_qingshilu_1768(text, start_vol="卷之八百二", end_vol="卷之八百二十六")
                if sliced:
                    text = sliced
            chunks = re.split(r"○|\n\s*\n", text)
            per_file_count = 0
            for chunk in chunks:
                cleaned = re.sub(r"\s+", " ", chunk).strip()
                if len(cleaned) < 35 or len(cleaned) > 1200:
                    continue
                matched = [kw for kw in ARCHIVE_KEYWORDS if kw in cleaned]
                if not matched:
                    continue
                cur.execute(
                    "INSERT INTO passages (source, keywords, content) VALUES (?, ?, ?)",
                    (txt_path.stem, " ".join(matched), cleaned[:480]),
                )
                inserted += 1
                per_file_count += 1
                if per_file_count >= 600:
                    break

    cur.execute("CREATE INDEX idx_passages_keywords ON passages(keywords)")
    conn.commit()
    conn.close()
    return inserted


def main() -> None:
    CHRONICLE_PATH.parent.mkdir(parents=True, exist_ok=True)
    shilu = REF_DIR / "06大清高宗纯皇帝实录（1500卷）（乾隆朝）.txt"
    chronicle = build_1768_chronicle(shilu)
    CHRONICLE_PATH.write_text(json.dumps(chronicle, ensure_ascii=False, indent=2), encoding="utf-8")

    count = build_sqlite_archive(DB_PATH)
    print(f"Built {CHRONICLE_PATH} and {DB_PATH} ({count} historical passages indexed).")


if __name__ == "__main__":
    main()
