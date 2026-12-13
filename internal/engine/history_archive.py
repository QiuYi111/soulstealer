"""Millisecond-latency Qing historical archive lookup for the Tianyi world engine."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Dict, List


from internal.engine.llm_async import get_resource_root

CHRONICLE_PATH = get_resource_root() / "data" / "chronicle_1768.json"
DB_PATH = get_resource_root() / "data" / "history_archive.db"

SEARCH_TERMS = [
    "叫魂", "割辫", "剪辫", "邪术", "妖术", "德清", "湖州", "仁和", "苏州", "杭州",
    "浙江", "江苏", "山东", "直隶", "永德", "彰宝", "富尼汉", "傅恒", "刘统勋", "阮呈麟",
    "雨泽", "旱", "水灾", "蝗", "赈", "米价", "漕运", "运河",
    "夹棍", "刑讯", "诬告", "保甲", "英吉利", "西洋", "缅甸", "军机", "告示", "辟谣",
]


class HistoryArchive:
    """Fast local SQLite + JSON lookup over 1768 Qingshilu and Qing gazetteers."""

    def __init__(self, db_path: Path = DB_PATH, chronicle_path: Path = CHRONICLE_PATH):
        self.db_path = db_path
        self.chronicle_path = chronicle_path
        self._chronicle: Dict[str, List[str]] = {}
        if self.chronicle_path.exists():
            try:
                self._chronicle = json.loads(self.chronicle_path.read_text(encoding="utf-8"))
            except Exception:
                self._chronicle = {}

    def get_month_chronicle(self, date_label: str) -> str:
        """Return 1768 Qingshilu historical anchors for the current lunar month."""
        for month, entries in self._chronicle.items():
            if month in date_label and entries:
                return "\n".join(f"- {e}" for e in entries[:3])
        for entries in self._chronicle.values():
            if entries:
                return "\n".join(f"- {e}" for e in entries[:2])
        return "（乾隆三十三年夏，征缅军需紧迫，江南二麦初收，民间暗传割辫流言。）"

    def search(self, query_text: str, limit: int = 3) -> List[Dict[str, str]]:
        """Return top relevant Qing primary-source passages in milliseconds."""
        if not self.db_path.exists():
            return []

        hits_terms = [t for t in SEARCH_TERMS if t in query_text]
        if not hits_terms:
            hits_terms = ["割辫", "德清"]

        conn = sqlite3.connect(str(self.db_path))
        try:
            cur = conn.cursor()
            conditions = " OR ".join(["keywords LIKE ? OR content LIKE ?" for _ in hits_terms[:4]])
            params: List[str] = []
            for t in hits_terms[:4]:
                like = f"%{t}%"
                params.extend([like, like])
            sql = f"SELECT source, content FROM passages WHERE {conditions} LIMIT ?"
            params.append(limit)  # type: ignore[arg-type]
            rows = cur.execute(sql, params).fetchall()
            return [{"source": r[0], "content": r[1]} for r in rows]
        finally:
            conn.close()
