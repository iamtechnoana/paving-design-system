"""
core/db.py — SQLite Proje Veritabanı
=====================================
Wizard state'ini kalıcı hale getirir. Tarayıcı kapansa / çökse bile
proje kaldığı yerden devam eder.

Schema:
    id          TEXT PRIMARY KEY  — make_project_id() formatı: 2026-03_ahmet-kaya_042
    user_id     TEXT              — Cloudflare Access: CF-Access-Authenticated-User-Email
    step        INTEGER           — Wizard adımı (1-6)
    status      TEXT              — draft / completed / sent / approved
    customer    TEXT              — JSON: musteri dict
    area_data   TEXT              — JSON: alan dict + waste_pct + iscilik_m2
                                    (site_photo / exclusion_mask numpy alanlar HARİÇ)
    stones      TEXT              — JSON: slots list
    pattern     TEXT              — JSON: {"style": "disintegration"}
    bom         TEXT              — JSON: bom_rows list
    render_url  TEXT              — Son render dosya URL'i
    files       TEXT              — JSON: {render, pdf, xlsx, dxf, html}
    crm_id      TEXT              — M2: CRM fırsat ID'si
    created_at  TIMESTAMP
    updated_at  TIMESTAMP

Ortam değişkeni:
    DB_PATH = /data/paving.db  (varsayılan)
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DB_PATH = os.environ.get("DB_PATH", "/data/paving.db")

# alan dict'inden çıkarılacak numpy/binary alanlar
_AREA_SKIP = {"site_photo", "exclusion_mask"}


class ProjectDB:

    def __init__(self, path: str = DB_PATH):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _conn(self):
        con = sqlite3.connect(str(self.path), check_same_thread=False)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _init_db(self) -> None:
        with self._conn() as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS projects (
                    id          TEXT PRIMARY KEY,
                    user_id     TEXT,
                    step        INTEGER  DEFAULT 1,
                    status      TEXT     DEFAULT 'draft',
                    customer    TEXT,
                    area_data   TEXT,
                    stones      TEXT,
                    pattern     TEXT,
                    bom         TEXT,
                    render_url  TEXT,
                    files       TEXT,
                    crm_id      TEXT,
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL
                )
            """)
            con.execute("""
                CREATE INDEX IF NOT EXISTS idx_projects_updated
                ON projects (updated_at DESC)
            """)

    # ─── Write ────────────────────────────────────────────────────────────────

    def upsert(self, project_id: str, state: dict[str, Any],
               user_id: str | None = None) -> None:
        """
        session_state'ten alınan state dict'ini kaydeder (INSERT or UPDATE).

        state beklenen anahtarlar:
            adim, status, musteri, alan, slots, desen, bom, waste_pct, iscilik_m2

        Binary/numpy alanlar (site_photo, exclusion_mask vb.) alan içinde
        bulunsa bile otomatik çıkarılır.
        """
        now = _now()

        alan = state.get("alan", {})
        area_data = {k: v for k, v in alan.items() if k not in _AREA_SKIP}
        # waste_pct / iscilik_m2 alan ile birlikte saklanır (schema değişikliği gerekmez)
        area_data["waste_pct"]  = state.get("waste_pct", 10)
        area_data["iscilik_m2"] = state.get("iscilik_m2", 0)

        with self._conn() as con:
            exists = con.execute(
                "SELECT id FROM projects WHERE id = ?", (project_id,)
            ).fetchone()

            if exists:
                con.execute("""
                    UPDATE projects SET
                        step       = ?,
                        status     = ?,
                        customer   = ?,
                        area_data  = ?,
                        stones     = ?,
                        pattern    = ?,
                        bom        = ?,
                        updated_at = ?
                    WHERE id = ?
                """, (
                    state.get("adim", 1),
                    state.get("status", "draft"),
                    _j(state.get("musteri")),
                    _j(area_data),
                    _j(state.get("slots")),
                    _j({"style": state.get("desen", "disintegration")}),
                    _j(state.get("bom")),
                    now,
                    project_id,
                ))
            else:
                con.execute("""
                    INSERT INTO projects
                        (id, user_id, step, status, customer, area_data,
                         stones, pattern, bom, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    project_id,
                    user_id,
                    state.get("adim", 1),
                    state.get("status", "draft"),
                    _j(state.get("musteri")),
                    _j(area_data),
                    _j(state.get("slots")),
                    _j({"style": state.get("desen", "disintegration")}),
                    _j(state.get("bom")),
                    now,
                    now,
                ))

    def update_files(self, project_id: str,
                     render_url: str | None = None,
                     files: dict | None = None) -> None:
        """Render tamamlandığında / PDF üretildiğinde dosya URL'lerini günceller."""
        now = _now()
        with self._conn() as con:
            if render_url is not None:
                con.execute(
                    "UPDATE projects SET render_url=?, updated_at=? WHERE id=?",
                    (render_url, now, project_id),
                )
            if files is not None:
                con.execute(
                    "UPDATE projects SET files=?, updated_at=? WHERE id=?",
                    (_j(files), now, project_id),
                )

    def update_status(self, project_id: str, status: str,
                      crm_id: str | None = None) -> None:
        """Proje durumunu günceller (M2: CRM entegrasyonu)."""
        now = _now()
        with self._conn() as con:
            if crm_id is not None:
                con.execute(
                    "UPDATE projects SET status=?, crm_id=?, updated_at=? WHERE id=?",
                    (status, crm_id, now, project_id),
                )
            else:
                con.execute(
                    "UPDATE projects SET status=?, updated_at=? WHERE id=?",
                    (status, now, project_id),
                )

    # ─── Read ─────────────────────────────────────────────────────────────────

    def load(self, project_id: str) -> dict[str, Any] | None:
        """
        Projeyi yükler. session_state'e atanabilecek dict döndürür.
        Binary alanlar (site_photo, exclusion_mask, grid, render_img vb.) bulunmaz —
        kullanıcının bunları yeniden yüklemesi / üretmesi gerekir.
        """
        with self._conn() as con:
            row = con.execute(
                "SELECT * FROM projects WHERE id = ?", (project_id,)
            ).fetchone()

        if not row:
            return None

        area_raw = _uj(row["area_data"]) or {}
        pattern_obj = _uj(row["pattern"]) or {}

        return {
            "project_id":  project_id,
            "user_id":     row["user_id"],
            "adim":        row["step"],
            "status":      row["status"],
            "musteri":     _uj(row["customer"]) or {},
            "alan":        {k: v for k, v in area_raw.items()
                            if k not in ("waste_pct", "iscilik_m2")},
            "slots":       _uj(row["stones"]) or [],
            "desen":       pattern_obj.get("style", "disintegration"),
            "bom":         _uj(row["bom"]),
            "waste_pct":   area_raw.get("waste_pct", 10),
            "iscilik_m2":  area_raw.get("iscilik_m2", 0),
            "render_url":  row["render_url"],
            "files":       _uj(row["files"]) or {},
            "crm_id":      row["crm_id"],
            "created_at":  row["created_at"],
            "updated_at":  row["updated_at"],
        }

    def list_projects(self, limit: int = 50,
                      status: str | None = None,
                      user_id: str | None = None) -> list[dict[str, Any]]:
        """Proje listesi — sidebar ve M2 Admin Panel için."""
        params: list[Any] = []
        clauses: list[str] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if user_id:
            clauses.append("user_id = ?")
            params.append(user_id)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.append(limit)

        with self._conn() as con:
            rows = con.execute(f"""
                SELECT id, user_id, step, status, customer, crm_id,
                       created_at, updated_at
                FROM projects
                {where}
                ORDER BY updated_at DESC
                LIMIT ?
            """, params).fetchall()

        result = []
        for row in rows:
            customer = _uj(row["customer"]) or {}
            result.append({
                "id":         row["id"],
                "user_id":    row["user_id"],
                "step":       row["step"],
                "status":     row["status"],
                "musteri_ad": customer.get("ad", "—"),
                "proje_ad":   customer.get("proje_ad", ""),
                "crm_id":     row["crm_id"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            })
        return result

    def delete(self, project_id: str) -> None:
        with self._conn() as con:
            con.execute("DELETE FROM projects WHERE id = ?", (project_id,))


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _j(obj: Any) -> str | None:
    if obj is None:
        return None
    return json.dumps(obj, ensure_ascii=False, default=str)


def _uj(s: str | None) -> Any:
    if not s:
        return None
    try:
        return json.loads(s)
    except (json.JSONDecodeError, TypeError):
        return None


def _now() -> str:
    return datetime.now(tz=timezone.utc).isoformat(timespec="milliseconds")


# ─── Singleton ────────────────────────────────────────────────────────────────

_instance: ProjectDB | None = None


def get_db() -> ProjectDB:
    global _instance
    if _instance is None:
        _instance = ProjectDB()
    return _instance
