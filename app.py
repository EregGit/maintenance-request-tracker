"""Maintenance Request Tracker — REST API by Ereg Erig.

A small property-management maintenance tracker built with Python's
standard library only: http.server for the REST layer, sqlite3 for
storage. No external dependencies, so it runs anywhere Python 3.10+ does.

Endpoints
---------
GET    /requests                 list (filters: status, priority, category, q)
POST   /requests                 create a request
GET    /requests/{id}            fetch one request
PATCH  /requests/{id}            update status / priority / assignee
DELETE /requests/{id}            delete a request
GET    /stats                    counts by status and priority

Run:  python3 app.py            (serves on http://localhost:8000)
Test: python3 -m unittest discover -s tests
"""

from __future__ import annotations

import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DB_PATH = Path(__file__).with_name("maintenance.db")
PRIORITIES = ("Low", "Medium", "High", "Urgent")
STATUSES = ("Open", "In Progress", "Completed")
CATEGORIES = ("Plumbing", "HVAC", "Electrical", "Appliance", "General", "Safety")

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    property    TEXT NOT NULL,
    unit        TEXT NOT NULL,
    resident    TEXT NOT NULL,
    category    TEXT NOT NULL CHECK (category IN
                    ('Plumbing','HVAC','Electrical','Appliance','General','Safety')),
    priority    TEXT NOT NULL DEFAULT 'Medium' CHECK (priority IN
                    ('Low','Medium','High','Urgent')),
    status      TEXT NOT NULL DEFAULT 'Open' CHECK (status IN
                    ('Open','In Progress','Completed')),
    description TEXT NOT NULL,
    assignee    TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

SEED = [
    ("Ridgeview Apartments", "204", "Demo Resident A", "Plumbing", "High",
     "Open", "Kitchen faucet leaking under the sink, bucket in place."),
    ("Ridgeview Apartments", "117", "Demo Resident B", "HVAC", "Urgent",
     "In Progress", "AC not cooling, unit above 85 degrees."),
    ("Summit Townhomes", "12B", "Demo Resident C", "Electrical", "Medium",
     "Open", "Hallway light flickers and trips the breaker."),
    ("Summit Townhomes", "7A", "Demo Resident D", "Appliance", "Low",
     "Completed", "Dishwasher door latch replaced."),
    ("Ridgeview Apartments", "310", "Demo Resident E", "Safety", "High",
     "Open", "Parking gate arm stuck halfway open."),
]


def connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    return conn


def seed_if_empty(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM requests").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO requests (property, unit, resident, category,"
            " priority, status, description) VALUES (?, ?, ?, ?, ?, ?, ?)",
            SEED,
        )
        conn.commit()


def validate_new(payload: dict) -> list[str]:
    errors = []
    for field in ("property", "unit", "resident", "description"):
        if not str(payload.get(field, "")).strip():
            errors.append(f"{field} is required")
    if payload.get("category") not in CATEGORIES:
        errors.append(f"category must be one of {', '.join(CATEGORIES)}")
    if payload.get("priority", "Medium") not in PRIORITIES:
        errors.append(f"priority must be one of {', '.join(PRIORITIES)}")
    return errors


class Store:
    """Thin data layer so the API logic is testable without HTTP."""

    def __init__(self, db_path: Path = DB_PATH):
        self.conn = connect(db_path)
        seed_if_empty(self.conn)

    def list(self, filters: dict) -> list[dict]:
        sql = "SELECT * FROM requests WHERE 1=1"
        args: list[str] = []
        for key in ("status", "priority", "category"):
            if filters.get(key):
                sql += f" AND {key} = ?"
                args.append(filters[key])
        if filters.get("q"):
            sql += " AND (description LIKE ? OR property LIKE ? OR unit LIKE ?)"
            args += [f"%{filters['q']}%"] * 3
        sql += (" ORDER BY CASE priority WHEN 'Urgent' THEN 0 WHEN 'High' THEN 1"
                " WHEN 'Medium' THEN 2 ELSE 3 END, created_at DESC, id DESC")
        return [dict(r) for r in self.conn.execute(sql, args)]

    def create(self, payload: dict) -> dict:
        cur = self.conn.execute(
            "INSERT INTO requests (property, unit, resident, category,"
            " priority, description) VALUES (?, ?, ?, ?, ?, ?)",
            (payload["property"].strip(), payload["unit"].strip(),
             payload["resident"].strip(), payload["category"],
             payload.get("priority", "Medium"), payload["description"].strip()),
        )
        self.conn.commit()
        return self.get(cur.lastrowid)

    def get(self, request_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
        return dict(row) if row else None

    def update(self, request_id: int, payload: dict) -> dict | None:
        allowed = {k: v for k, v in payload.items()
                   if k in ("status", "priority", "assignee")}
        if "status" in allowed and allowed["status"] not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        if "priority" in allowed and allowed["priority"] not in PRIORITIES:
            raise ValueError(f"priority must be one of {', '.join(PRIORITIES)}")
        if not allowed or self.get(request_id) is None:
            return self.get(request_id)
        assignments = ", ".join(f"{k} = ?" for k in allowed)
        self.conn.execute(f"UPDATE requests SET {assignments} WHERE id = ?",
                          (*allowed.values(), request_id))
        self.conn.commit()
        return self.get(request_id)

    def delete(self, request_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM requests WHERE id = ?", (request_id,))
        self.conn.commit()
        return cur.rowcount > 0

    def stats(self) -> dict:
        by_status = dict(self.conn.execute(
            "SELECT status, COUNT(*) FROM requests GROUP BY status"))
        by_priority = dict(self.conn.execute(
            "SELECT priority, COUNT(*) FROM requests GROUP BY priority"))
        total = self.conn.execute("SELECT COUNT(*) FROM requests").fetchone()[0]
        return {"total": total, "by_status": by_status, "by_priority": by_priority}


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: dict | list) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _payload(self) -> dict:
            length = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(length) or b"{}")

        def _request_id(self, path: str) -> int | None:
            parts = path.strip("/").split("/")
            if len(parts) == 2 and parts[0] == "requests" and parts[1].isdigit():
                return int(parts[1])
            return None

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/requests":
                filters = {k: v[0] for k, v in parse_qs(parsed.query).items()}
                self._send(200, store.list(filters))
            elif parsed.path == "/stats":
                self._send(200, store.stats())
            elif (rid := self._request_id(parsed.path)) is not None:
                item = store.get(rid)
                self._send(200 if item else 404, item or {"error": "not found"})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if urlparse(self.path).path != "/requests":
                return self._send(404, {"error": "not found"})
            payload = self._payload()
            errors = validate_new(payload)
            if errors:
                return self._send(422, {"errors": errors})
            self._send(201, store.create(payload))

        def do_PATCH(self):
            rid = self._request_id(urlparse(self.path).path)
            if rid is None:
                return self._send(404, {"error": "not found"})
            try:
                item = store.update(rid, self._payload())
            except ValueError as exc:
                return self._send(422, {"errors": [str(exc)]})
            self._send(200 if item else 404, item or {"error": "not found"})

        def do_DELETE(self):
            rid = self._request_id(urlparse(self.path).path)
            if rid is None or not store.delete(rid):
                return self._send(404, {"error": "not found"})
            self._send(200, {"deleted": rid})

        def log_message(self, *args):  # keep console quiet
            pass

    return Handler


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8000), make_handler(Store()))
    print("Maintenance Request Tracker API on http://localhost:8000/requests")
    server.serve_forever()
