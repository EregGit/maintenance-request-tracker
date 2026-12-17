# Maintenance Request Tracker

Built by **Ereg Erig** — a property-management maintenance tracker with a
REST API, SQL storage, priority triage, and a live interactive demo.

## What it does
Residents submit maintenance requests (property, unit, category, priority,
description). Staff triage them by priority and status, search and filter
the queue, assign work, and mark requests complete. A stats endpoint
summarizes open / in-progress / completed counts for a dashboard.

## Stack
- **Python 3.10+** REST API (`http.server`, no external dependencies)
- **SQLite** via `sqlite3`, with CHECK constraints for category / priority / status
- **unittest** test suite covering create, filter, search, update, delete, validation
- Interactive front-end demo (seeded fictional data) mirroring the same workflow

## Run it
```bash
python3 app.py                       # http://localhost:8000/requests
python3 -m unittest discover -s tests
```

## API
| Method | Path | Purpose |
|---|---|---|
| GET | `/requests?status=Open&priority=Urgent&q=gate` | List, filter, search (urgent first) |
| POST | `/requests` | Create (422 with errors on invalid input) |
| GET | `/requests/{id}` | Fetch one |
| PATCH | `/requests/{id}` | Update status / priority / assignee |
| DELETE | `/requests/{id}` | Delete |
| GET | `/stats` | Counts by status and priority |

Example:
```bash
curl -X POST localhost:8000/requests -H 'Content-Type: application/json' -d '{
  "property": "Ridgeview Apartments", "unit": "204",
  "resident": "Demo Resident", "category": "Plumbing",
  "priority": "High", "description": "Kitchen faucet leaking under the sink."
}'
```

## Design notes
- Validation lives in one place (`validate_new`) and is mirrored by SQL
  CHECK constraints, so bad data can't enter through any path.
- The data layer (`Store`) is separate from the HTTP layer, which keeps the
  logic unit-testable without spinning up a server.
- Next steps for production: swap SQLite for PostgreSQL, add auth and
  per-property scoping, and notify residents on status changes.
