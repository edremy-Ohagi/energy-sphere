from __future__ import annotations

import csv
import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from .domain import Friend, LegacyData, now, timestamp

APP_ID = 0x434C5545
SCHEMA_VERSION = 1
SCHEMA = f"""
PRAGMA application_id = {APP_ID};
PRAGMA user_version = {SCHEMA_VERSION};
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS imports (
    id INTEGER PRIMARY KEY, digest TEXT NOT NULL UNIQUE, filename TEXT NOT NULL,
    imported_at TEXT NOT NULL, original_text TEXT NOT NULL, notes TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS friends (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    uid TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
    opening_received INTEGER NOT NULL DEFAULT 0 CHECK(opening_received >= 0),
    opening_sent INTEGER NOT NULL DEFAULT 0 CHECK(opening_sent >= 0),
    created_at TEXT NOT NULL, observed_since TEXT NOT NULL,
    legacy_inactive INTEGER NOT NULL DEFAULT 0 CHECK(legacy_inactive IN (0,1)),
    manual_inactive INTEGER NOT NULL DEFAULT 0 CHECK(manual_inactive IN (0,1)),
    relationship_lost INTEGER NOT NULL DEFAULT 0 CHECK(relationship_lost IN (0,1)),
    archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
    source_line TEXT NOT NULL DEFAULT '', import_id INTEGER REFERENCES imports(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS unique_friend_uid ON friends(uid) WHERE uid <> '';
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY, friend_id INTEGER NOT NULL REFERENCES friends(id),
    kind TEXT NOT NULL CHECK(kind IN ('receive','send','pair')),
    quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 99999),
    occurred_at TEXT NOT NULL, created_at TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '', voided INTEGER NOT NULL DEFAULT 0 CHECK(voided IN (0,1))
);
CREATE INDEX IF NOT EXISTS entries_friend ON entries(friend_id, voided, occurred_at);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL, action TEXT NOT NULL,
    details TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: Path, *, auto_backup: bool = True):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir = self.path.parent / "backups"
        self.auto_backup = auto_backup
        self._backed_up = False
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA busy_timeout=5000")
        tables = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables:
            try:
                self._validate(self.conn)
            except Exception:
                self.conn.close()
                raise
        else:
            self.conn.executescript(SCHEMA)
            self.conn.executemany(
                "INSERT INTO settings(key,value) VALUES (?,?)",
                [
                    ("inactivity_days", "30"),
                    ("memo", ""),
                ],
            )
            self.conn.commit()

    def close(self):
        self.conn.close()

    @staticmethod
    def _validate(conn: sqlite3.Connection):
        if conn.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
            raise ValueError("此文件不是线索记录器的数据库备份。")
        if conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("数据库版本不兼容，请使用对应版本的线索记录器。")
        required = {"friends", "entries", "settings", "imports", "audit"}
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not required.issubset(tables):
            raise ValueError("数据库缺少必要的数据表。")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("数据库完整性检查失败。")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("数据库包含无效的好友关联。")

    def setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    @property
    def threshold(self) -> int:
        return int(self.setting("inactivity_days", "30"))

    @contextmanager
    def _write(self):
        if self.auto_backup and not self._backed_up:
            self.backup(label="auto")
            self._backed_up = True
        with self.conn:
            yield

    def _audit(self, action: str, details: dict):
        self.conn.execute(
            "INSERT INTO audit(occurred_at,action,details) VALUES (?,?,?)",
            (
                timestamp(),
                action,
                json.dumps(details, ensure_ascii=False),
            ),
        )

    def set_setting(self, key: str, value: str):
        if key == "inactivity_days" and not 1 <= int(value) <= 3650:
            raise ValueError("不活跃阈值应为 1～3650 天。")
        if self.setting(key) == value:
            return
        with self._write():
            self.conn.execute(
                "INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def list_friends(self) -> list[Friend]:
        rows = self.conn.execute("""
            SELECT f.*,
                f.opening_received + COALESCE(e.received,0) AS received,
                f.opening_sent + COALESCE(e.sent,0) AS sent, e.last_exchange
            FROM friends f LEFT JOIN (
                SELECT friend_id,
                    SUM(CASE WHEN kind IN ('receive','pair') THEN quantity ELSE 0 END) AS received,
                    SUM(CASE WHEN kind IN ('send','pair') THEN quantity ELSE 0 END) AS sent,
                    MAX(occurred_at) AS last_exchange
                FROM entries WHERE voided=0 GROUP BY friend_id
            ) e ON e.friend_id=f.id
        """).fetchall()
        return [Friend(**{k: r[k] for k in Friend.__dataclass_fields__}) for r in rows]

    def friend(self, friend_id: int) -> Friend:
        return next((f for f in self.list_friends() if f.id == friend_id), None) or self._missing()

    @staticmethod
    def _missing():
        raise ValueError("好友不存在。")

    def save_friend(
        self,
        name: str,
        uid: str = "",
        note: str = "",
        *,
        friend_id: int | None = None,
        opening_received: int = 0,
        opening_sent: int = 0,
        manual_inactive: bool = False,
        relationship_lost: bool = False,
    ) -> int:
        name, uid = name.strip(), uid.strip()
        if not name:
            raise ValueError("请填写好友昵称。")
        if min(opening_received, opening_sent) < 0:
            raise ValueError("期初数量不能为负数。")
        if (
            uid
            and self.conn.execute(
                "SELECT id FROM friends WHERE uid=? AND id<>?",
                (
                    uid,
                    friend_id or -1,
                ),
            ).fetchone()
        ):
            raise ValueError("这个 UID 已经存在，请检查是否为同一位好友。")
        old = self.friend(friend_id) if friend_id else None
        values = (name, uid, note, opening_received, opening_sent, int(manual_inactive), int(relationship_lost))
        with self._write():
            if old:
                self.conn.execute(
                    "UPDATE friends SET name=?,uid=?,note=?,opening_received=?,"
                    "opening_sent=?,manual_inactive=?,relationship_lost=? WHERE id=?",
                    (*values, friend_id),
                )
            else:
                current = timestamp()
                cur = self.conn.execute(
                    "INSERT INTO friends(name,uid,note,opening_received,opening_sent,"
                    "manual_inactive,relationship_lost,created_at,observed_since) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (*values, current, current),
                )
                friend_id = cur.lastrowid
            self._audit("edit_friend" if old else "add_friend", {"friend_id": friend_id, "name": name})
        return friend_id

    def set_flags(self, friend_id: int, **flags):
        allowed = {"manual_inactive", "relationship_lost", "archived", "legacy_inactive"}
        if not flags or not flags.keys() <= allowed:
            raise ValueError("无效的好友状态。")
        self.friend(friend_id)
        with self._write():
            fields = ",".join(f"{k}=?" for k in flags)
            self.conn.execute(
                f"UPDATE friends SET {fields} WHERE id=?", (*[int(bool(v)) for v in flags.values()], friend_id)
            )
            self._audit("friend_status", {"friend_id": friend_id, **flags})

    def add_entry(
        self, friend_id: int, kind: str, quantity: int = 1, occurred_at: datetime | str | None = None, note: str = ""
    ) -> int:
        friend = self.friend(friend_id)
        if friend.archived:
            raise ValueError("请先恢复已归档的好友，再记录往来。")
        if kind not in {"receive", "send", "pair"} or type(quantity) is not int or not 1 <= quantity <= 99999:
            raise ValueError("数量应为 1～99999 的整数，方向应为收到、送出或互送。")
        occurred = timestamp(occurred_at)
        if datetime.fromisoformat(occurred) > now():
            raise ValueError("往来时间不能晚于现在。")
        with self._write():
            cur = self.conn.execute(
                "INSERT INTO entries(friend_id,kind,quantity,occurred_at,created_at,note) VALUES (?,?,?,?,?,?)",
                (
                    friend_id,
                    kind,
                    quantity,
                    occurred,
                    timestamp(),
                    note,
                ),
            )
            entry_id = cur.lastrowid
            self._audit("add_entry", {"entry_id": entry_id, "friend_id": friend_id})
        return entry_id

    def entries(self, friend_id: int | None = None) -> list[dict]:
        where, params = ("WHERE e.friend_id=?", (friend_id,)) if friend_id else ("", ())
        return [
            dict(r)
            for r in self.conn.execute(
                f"SELECT e.*,f.name,f.uid FROM entries e JOIN friends f ON f.id=e.friend_id {where} "
                "ORDER BY e.occurred_at DESC,e.id DESC",
                params,
            )
        ]

    def void_entry(self, entry_id: int):
        row = self.conn.execute("SELECT * FROM entries WHERE id=? AND voided=0", (entry_id,)).fetchone()
        if not row:
            raise ValueError("这条记录不存在或已被撤销。")
        with self._write():
            self.conn.execute("UPDATE entries SET voided=1 WHERE id=?", (entry_id,))
            self._audit("void_entry", {"entry_id": entry_id})

    def undo_last_entry(self) -> dict:
        row = self.conn.execute(
            "SELECT e.*,f.name FROM entries e JOIN friends f ON e.friend_id=f.id "
            "WHERE e.voided=0 ORDER BY e.id DESC LIMIT 1"
        ).fetchone()
        if not row:
            raise ValueError("还没有可以撤销的收送记录；导入的期初数量可在好友详情中校准。")
        self.void_entry(row["id"])
        return dict(row)

    def has_import(self, digest: str) -> bool:
        return bool(self.conn.execute("SELECT 1 FROM imports WHERE digest=?", (digest,)).fetchone())

    def import_legacy(self, data: LegacyData, filename: str = "Ar.txt") -> int:
        if self.has_import(data.digest):
            return 0
        names = {f.name for f in self.list_friends()}
        repeated = names.intersection(f.name for f in data.friends)
        if repeated:
            raise ValueError("导入中包含已有好友，为避免重复累计，请先检查：" + "、".join(sorted(repeated)))
        current = timestamp()
        with self._write():
            cur = self.conn.execute(
                "INSERT INTO imports(digest,filename,imported_at,original_text,notes) VALUES (?,?,?,?,?)",
                (
                    data.digest,
                    filename,
                    current,
                    data.original_text,
                    data.notes,
                ),
            )
            import_id = cur.lastrowid
            self.conn.executemany(
                "INSERT INTO friends(name,opening_received,opening_sent,created_at,"
                "observed_since,legacy_inactive,source_line,import_id) VALUES (?,?,?,?,?,?,?,?)",
                [
                    (f.name, f.received, f.sent, current, current, int(f.inactive), f.original, import_id)
                    for f in data.friends
                ],
            )
            if data.notes:
                previous = self.setting("memo")
                addition = f"从 {filename} 保留的备注（未计入收送数量）\n\n{data.notes}"
                memo = f"{previous}\n\n{addition}" if previous else addition
                self.conn.execute("UPDATE settings SET value=? WHERE key='memo'", (memo,))
            self._audit("import", {"filename": filename, "count": len(data.friends), "digest": data.digest})
        return len(data.friends)

    def backup(self, destination: Path | None = None, *, label: str = "manual") -> Path:
        if destination is None:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = now().strftime("%Y%m%d-%H%M%S-%f")
            destination = self.backup_dir / f"{label}-{stamp}.sqlite3"
        destination = Path(destination).resolve()
        if destination == self.path:
            raise ValueError("备份文件不能覆盖正在使用的数据库。")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(destination)) as target:
            self.conn.backup(target)
        if label == "auto":
            for old in sorted(self.backup_dir.glob("auto-*.sqlite3"), reverse=True)[30:]:
                old.unlink()
        return destination

    def restore(self, source: Path) -> Path:
        source = Path(source).resolve()
        if source == self.path:
            raise ValueError("请选择备份文件，而不是当前数据库。")
        readonly = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
        try:
            self._validate(readonly)
            safety = self.backup(label="before-restore")
            readonly.backup(self.conn)
            self.conn.commit()
            self._backed_up = False
            return safety
        finally:
            readonly.close()

    def export_csv(self, destination: Path):
        friends = sorted(
            self.list_friends(), key=lambda f: (f.archived, f.is_inactive(self.threshold), -f.balance, f.name)
        )
        with Path(destination).open("w", encoding="utf-8-sig", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["好友", "UID", "累计收到", "累计送出", "收到减送出", "状态", "最近往来", "备注"])
            for f in friends:
                # Keep user-supplied spreadsheet values as text, including formula-like nicknames.
                def text(value):
                    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value

                writer.writerow(
                    [
                        text(f.name),
                        text(f.uid),
                        f.received,
                        f.sent,
                        f.balance,
                        "已归档" if f.archived else f.inactivity_reason(self.threshold) or "活跃",
                        f.last_exchange or "历史日期未知",
                        text(f.note),
                    ]
                )
