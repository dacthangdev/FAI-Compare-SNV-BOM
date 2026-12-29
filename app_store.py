import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path


SHIFT_PATTERN = r"(?:(?P<shift>[DN])\s+)?"
LANE_PATTERN = r"(?P<lane>[A-Za-z]+\s*[0-9]+)"
LINE_PATTERN = re.compile(
    rf"^{SHIFT_PATTERN}(?P<line>[A-Za-z0-9_-]+)\s+(?P<model>[A-Za-z0-9_-]+)\s+"
    rf"{LANE_PATTERN}\s+(?P<sn>[A-Za-z0-9_-]+)$",
    re.IGNORECASE,
)
XLS_HEADER = bytes.fromhex("D0CF11E0A1B11AE1")


def save_config(path, config):
    if not isinstance(config, dict):
        raise ValueError("Configuration must be a model-to-family mapping.")
    for model, family in config.items():
        if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", model):
            raise ValueError(f"Invalid model: {model!r}")
        if (
            not isinstance(family, str)
            or not family.strip()
            or family != family.strip()
            or family.endswith(".")
            or any(ord(char) < 32 or char in '<>:"/\\|?*' for char in family)
        ):
            raise ValueError(f"Invalid family name for model {model}.")
    target = Path(path)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent, suffix=".tmp", delete=False
        ) as temp:
            temp_name = temp.name
            json.dump(config, temp, ensure_ascii=False, indent=2)
            temp.write("\n")
        os.replace(temp_name, target)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def validate_input(text, config):
    seen = set()
    errors = []
    count = 0
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        match = LINE_PATTERN.fullmatch(line.strip())
        if not match:
            errors.append(f"Line {number}: invalid format.")
            continue
        model = match.group("model")
        sn = match.group("sn")
        if model not in config:
            errors.append(f"Line {number}: model {model} is not configured.")
        if sn.lower() in {"none", "null", "n", "na"} or sn == "-":
            errors.append(f"Line {number}: invalid SN.")
        if sn in seen:
            errors.append(f"Line {number}: duplicate SN {sn}.")
        seen.add(sn)
        count += 1
    if not count and not errors:
        errors.append("Please enter at least one SN.")
    return errors


def save_bom(root, model, stage, content, replace=False):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", model):
        raise ValueError("Invalid model.")
    if stage not in ("SMT1", "SMT2"):
        raise ValueError("Invalid stage.")
    if not content.startswith(XLS_HEADER):
        raise ValueError("The file must be a legacy Excel .xls file.")
    directory = Path(root) / "templates" / "BOM" / stage
    directory.mkdir(parents=True, exist_ok=True)
    suffix = "A2" if stage == "SMT1" else "A1"
    target = directory / f"{model}{suffix}.xls"
    if target.exists() and not replace:
        raise FileExistsError("BOM already exists; confirm before overwriting.")
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, suffix=".tmp", delete=False) as temp:
            temp_name = temp.name
            temp.write(content)
        os.replace(temp_name, target)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)
    return target


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.activity_path = self.path.parent / "app_activity.txt"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    username TEXT NOT NULL, sn TEXT NOT NULL,
                    status TEXT NOT NULL, output_file TEXT, error TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                    username TEXT NOT NULL, action TEXT NOT NULL, details TEXT NOT NULL
                );
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(runs)")}
            if "superseded" not in columns:
                db.execute("ALTER TABLE runs ADD COLUMN superseded INTEGER NOT NULL DEFAULT 0")
            old_events = list(db.execute(
                "SELECT created_at, username, action, details FROM events ORDER BY id"
            )) if not self.activity_path.exists() else None
        if old_events is not None:
            temp_name = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=self.path.parent,
                    suffix=".tmp", delete=False
                ) as temp:
                    temp_name = temp.name
                    for created_at, username, action, details in old_events:
                        temp.write(self.format_event(created_at, username, action, details))
                os.replace(temp_name, self.activity_path)
            finally:
                if temp_name and os.path.exists(temp_name):
                    os.unlink(temp_name)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=30)) as db:
            with db:
                yield db

    def event(self, username, action, details):
        timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.activity_path.open("a", encoding="utf-8") as log:
            log.write(self.format_event(timestamp, username, action, details))

    @staticmethod
    def format_event(timestamp, username, action, details):
        return json.dumps({
            "time": timestamp, "user": username, "action": action, "details": details
        }, ensure_ascii=False) + "\n"

    def start(self, username, sn):
        with self.connect() as db:
            cursor = db.execute(
                "INSERT INTO runs (username, sn, status) VALUES (?, ?, 'running')",
                (username, sn),
            )
            return cursor.lastrowid

    def finish(self, run_id, status, output_file=None, error=None):
        if status not in ("success", "failed"):
            raise ValueError("Invalid run status")
        with self.connect() as db:
            if status == "success" and output_file:
                db.execute(
                    "UPDATE runs SET superseded = 1 "
                    "WHERE output_file = ? AND status = 'success' AND id != ?",
                    (output_file, run_id),
                )
            db.execute(
                "UPDATE runs SET status = ?, output_file = ?, error = ?, superseded = 0 WHERE id = ?",
                (status, output_file, error, run_id),
            )

    def history(self, username):
        with self.connect() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                "SELECT * FROM runs WHERE username = ? ORDER BY id DESC LIMIT 500",
                (username,),
            )]

