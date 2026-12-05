import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path


SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")


class Store:
    def __init__(self, directory: Path):
        self.directory = directory
        self.evidence = directory / "evidence"
        self.evidence.mkdir(parents=True, exist_ok=True)
        self.path = directory / "incidents.sqlite3"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS incidents(
                id TEXT PRIMARY KEY, camera_id TEXT NOT NULL, created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open', evidence_status TEXT NOT NULL DEFAULT 'recording',
                analysis_status TEXT NOT NULL DEFAULT 'pending', analysis TEXT, analysis_error TEXT)""")
            # Additive migrations preserve existing incident history.
            columns = {row['name'] for row in db.execute('PRAGMA table_info(incidents)')}
            for name, definition in [('trigger_type', "TEXT NOT NULL DEFAULT 'open_palm'"),
                                     ('acknowledged_at','TEXT'), ('dispatched_at','TEXT')]:
                if name not in columns:
                    db.execute(f'ALTER TABLE incidents ADD COLUMN {name} {definition}')
            db.execute("CREATE INDEX IF NOT EXISTS incident_time ON incidents(created_at DESC)")
            for row in db.execute("SELECT id FROM incidents WHERE evidence_status='recording'").fetchall():
                completed = self.file(row["id"], "mp4").is_file()
                db.execute("UPDATE incidents SET evidence_status=? WHERE id=?",
                           ("ready" if completed else "failed", row["id"]))
            db.execute("""UPDATE incidents SET analysis_status='failed',
                       analysis_error='Analysis interrupted by station shutdown.'
                       WHERE analysis_status IN ('pending','provisional')""")

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    @staticmethod
    def unpack(row):
        if row is None:
            return None
        item = dict(row)
        item["analysis"] = json.loads(item["analysis"]) if item["analysis"] else None
        return item

    def file(self, incident_id, extension):
        if not SAFE_ID.fullmatch(incident_id):
            raise ValueError("Invalid incident identifier")
        return self.evidence / f"{incident_id}.{extension}"

    def all(self):
        with self.connect() as db:
            return [self.unpack(row) for row in db.execute("SELECT * FROM incidents ORDER BY created_at DESC, rowid DESC")]

    def get(self, incident_id):
        with self.connect() as db:
            return self.unpack(db.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone())

    def create(self, incident_id, camera_id, created_at, trigger_type="open_palm"):
        if not SAFE_ID.fullmatch(incident_id):
            raise ValueError("Invalid incident identifier")
        with self.connect() as db:
            inserted = db.execute("INSERT OR IGNORE INTO incidents(id,camera_id,created_at,trigger_type) VALUES (?,?,?,?)",
                                  (incident_id, camera_id, created_at, trigger_type)).rowcount
        return self.get(incident_id) if inserted else None

    def update(self, incident_id, **changes):
        permitted = {"status", "analysis", "analysis_status", "analysis_error", "evidence_status", "acknowledged_at", "dispatched_at"}
        if not changes or changes.keys() - permitted:
            raise ValueError("Invalid incident update")
        if "analysis" in changes:
            changes["analysis"] = json.dumps(changes["analysis"]) if changes["analysis"] is not None else None
        with self.connect() as db:
            assignments = ", ".join(f"{key}=?" for key in changes)
            db.execute(f"UPDATE incidents SET {assignments} WHERE id=?", [*changes.values(), incident_id])
        return self.get(incident_id)

    def delete(self, incident_id):
        with self.connect() as db:
            return bool(db.execute("DELETE FROM incidents WHERE id=?", (incident_id,)).rowcount)
