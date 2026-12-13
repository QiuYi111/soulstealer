"""Structured SQLite + FTS5 store for the Tianyi World Engine (events, resources, relations, couriers)."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Dict, List, Optional

from internal.engine.models import ProvinceTruth, TianyiEntry, WorldState


class TianyiStore:
    """In-memory SQLite relational + FTS5 index mirroring WorldState for fast structured queries."""

    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._fts_enabled = False
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                id TEXT UNIQUE NOT NULL,
                day INTEGER NOT NULL,
                date_label TEXT NOT NULL,
                kind TEXT NOT NULL,
                actor TEXT NOT NULL,
                location TEXT NOT NULL,
                summary TEXT NOT NULL,
                visible_to TEXT NOT NULL,
                feasibility TEXT NOT NULL DEFAULT '可行落地'
            );
            CREATE INDEX IF NOT EXISTS idx_events_day ON events(day);
            CREATE INDEX IF NOT EXISTS idx_events_loc ON events(location);

            CREATE TABLE IF NOT EXISTS provinces (
                name TEXT PRIMARY KEY,
                weather TEXT NOT NULL,
                road_status TEXT NOT NULL,
                silver_taels INTEGER NOT NULL,
                grain_shi INTEGER NOT NULL,
                garrison TEXT NOT NULL,
                ground_truth TEXT NOT NULL,
                active_rumors TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS relations (
                src_id TEXT NOT NULL,
                dst_id TEXT NOT NULL,
                note TEXT NOT NULL,
                PRIMARY KEY (src_id, dst_id)
            );

            CREATE TABLE IF NOT EXISTS dispatches (
                id TEXT PRIMARY KEY,
                target_official_id TEXT NOT NULL,
                deliver_day INTEGER NOT NULL,
                summary TEXT NOT NULL,
                category TEXT NOT NULL,
                reply_to_id TEXT,
                ledger_entry_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_dispatches_day ON dispatches(deliver_day);
            """
        )
        try:
            cur.execute(
                "CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5(id UNINDEXED, actor, location, summary)"
            )
            self._fts_enabled = True
        except sqlite3.OperationalError:
            self._fts_enabled = False
        self.conn.commit()

    def sync_from_world(self, world: WorldState) -> None:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM events")
        cur.execute("DELETE FROM provinces")
        cur.execute("DELETE FROM relations")
        cur.execute("DELETE FROM dispatches")
        if self._fts_enabled:
            cur.execute("DELETE FROM events_fts")

        # Insert oldest-first so seq preserves chronological order
        for e in reversed(world.tianyi_ledger):
            self._insert_event_row(cur, e)

        for p in world.tianyi_provinces.values():
            self._upsert_province_row(cur, p)

        for oid, off in world.officials.items():
            for dst, note in off.relationships.items():
                cur.execute(
                    "INSERT OR REPLACE INTO relations (src_id, dst_id, note) VALUES (?, ?, ?)",
                    (oid, dst, note),
                )

        for d in world.pending_dispatches:
            cur.execute(
                """
                INSERT OR REPLACE INTO dispatches
                (id, target_official_id, deliver_day, summary, category, reply_to_id, ledger_entry_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (d.id, d.target_official_id, d.deliver_day, d.summary, d.category, d.reply_to_id, d.ledger_entry_id),
            )
        self.conn.commit()

    def _insert_event_row(self, cur: sqlite3.Cursor, e: TianyiEntry) -> None:
        vis_json = json.dumps(e.visible_to, ensure_ascii=False)
        cur.execute(
            """
            INSERT OR REPLACE INTO events
            (id, day, date_label, kind, actor, location, summary, visible_to, feasibility)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (e.id, e.day, e.date_label, e.kind, e.actor, e.location, e.summary, vis_json, e.feasibility),
        )
        if self._fts_enabled:
            cur.execute("DELETE FROM events_fts WHERE id = ?", (e.id,))
            cur.execute(
                "INSERT INTO events_fts (id, actor, location, summary) VALUES (?, ?, ?, ?)",
                (e.id, e.actor, e.location, e.summary),
            )

    def _upsert_province_row(self, cur: sqlite3.Cursor, p: ProvinceTruth) -> None:
        cur.execute(
            """
            INSERT OR REPLACE INTO provinces
            (name, weather, road_status, silver_taels, grain_shi, garrison, ground_truth, active_rumors)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                p.name,
                p.weather,
                p.road_status,
                p.silver_taels,
                p.grain_shi,
                p.garrison,
                p.ground_truth,
                json.dumps(p.active_rumors, ensure_ascii=False),
            ),
        )

    def add_event(self, entry: TianyiEntry) -> None:
        cur = self.conn.cursor()
        self._insert_event_row(cur, entry)
        self.conn.commit()

    def upsert_province(self, prov: ProvinceTruth) -> None:
        cur = self.conn.cursor()
        self._upsert_province_row(cur, prov)
        self.conn.commit()

    def sync_dispatches(self, world: WorldState) -> None:
        cur = self.conn.cursor()
        cur.execute("DELETE FROM dispatches")
        for d in world.pending_dispatches:
            cur.execute(
                """
                INSERT OR REPLACE INTO dispatches
                (id, target_official_id, deliver_day, summary, category, reply_to_id, ledger_entry_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (d.id, d.target_official_id, d.deliver_day, d.summary, d.category, d.reply_to_id, d.ledger_entry_id),
            )
        self.conn.commit()

    def query_visible_events(
        self,
        official_id: Optional[str] = None,
        public_only: bool = False,
        limit: int = 12,
    ) -> List[Dict[str, Any]]:
        cur = self.conn.cursor()
        rows = cur.execute("SELECT * FROM events ORDER BY day DESC, seq DESC LIMIT 120").fetchall()
        matched: List[Dict[str, Any]] = []
        for r in rows:
            vis = json.loads(r["visible_to"])
            is_public = "ALL" in vis
            if public_only and not is_public:
                continue
            if official_id is not None:
                if public_only and not is_public:
                    continue
                if not public_only and (is_public or official_id not in vis):
                    continue
            matched.append(dict(r))
            if len(matched) >= limit:
                break
        matched.reverse()
        return matched

    def search_events(
        self,
        query: str,
        location: Optional[str] = None,
        limit: int = 8,
    ) -> List[Dict[str, Any]]:
        cur = self.conn.cursor()
        tokens = [t for t in re.split(r"[\s，。；：、]+", query.strip()) if len(t) >= 2][:5]
        results: List[Dict[str, Any]] = []
        seen: set[str] = set()

        if self._fts_enabled and tokens:
            fts_q = " OR ".join(f'"{t.replace(chr(34), "")}"' for t in tokens)
            try:
                rows = cur.execute(
                    """
                    SELECT e.* FROM events e
                    JOIN events_fts f ON e.id = f.id
                    WHERE events_fts MATCH ?
                    ORDER BY e.day DESC, e.seq DESC
                    LIMIT ?
                    """,
                    (fts_q, limit),
                ).fetchall()
                for r in rows:
                    if r["id"] not in seen:
                        seen.add(r["id"])
                        results.append(dict(r))
            except sqlite3.OperationalError:
                pass

        if location and len(results) < limit:
            rows = cur.execute(
                "SELECT * FROM events WHERE location = ? ORDER BY day DESC, seq DESC LIMIT ?",
                (location, limit - len(results)),
            ).fetchall()
            for r in rows:
                if r["id"] not in seen:
                    seen.add(r["id"])
                    results.append(dict(r))

        if not results and tokens:
            like_pat = f"%{tokens[0]}%"
            rows = cur.execute(
                "SELECT * FROM events WHERE summary LIKE ? OR actor LIKE ? ORDER BY day DESC, seq DESC LIMIT ?",
                (like_pat, like_pat, limit),
            ).fetchall()
            for r in rows:
                if r["id"] not in seen:
                    seen.add(r["id"])
                    results.append(dict(r))

        results.sort(key=lambda x: (x["day"], x["seq"]))
        return results

    def query_relations(self, official_id: str) -> List[Dict[str, str]]:
        cur = self.conn.cursor()
        rows = cur.execute(
            "SELECT src_id, dst_id, note FROM relations WHERE src_id = ? OR dst_id = ?",
            (official_id, official_id),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_weather_courier_delay(self, province: str) -> int:
        cur = self.conn.cursor()
        row = cur.execute(
            "SELECT weather, road_status FROM provinces WHERE name = ?",
            (province,),
        ).fetchone()
        if not row:
            return 0
        road = str(row["road_status"])
        weather = str(row["weather"])
        if any(k in road for k in ("阻断", "塌方", "泥泞")):
            return 2
        if any(k in road for k in ("雨阻", "缓行")) or any(k in weather for k in ("暴雨", "涨水", "瘴雨", "风潮", "洪水")):
            return 1
        return 0
