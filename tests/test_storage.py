from __future__ import annotations

import csv
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path

from clue_recorder.domain import now
from clue_recorder.legacy import parse_legacy, read_legacy
from clue_recorder.storage import Store

ROOT = Path(__file__).resolve().parent.parent


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clue-test-")
        self.path = Path(self.temp.name) / "中文目录" / "clues.sqlite3"
        self.store = Store(self.path, auto_backup=False)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_example_roundtrip_and_groups(self):
        source = ROOT / "examples" / "Ar.example.txt"
        before = source.read_bytes()
        data = read_legacy(source)
        self.assertEqual(self.store.import_legacy(data), 5)
        self.assertEqual(self.store.import_legacy(data), 0)
        friends = self.store.list_friends()
        self.assertEqual(sum(f.is_inactive() for f in friends), 2)
        self.assertEqual(sum(not f.is_inactive() for f in friends), 3)
        self.assertEqual(sum(f.received for f in friends), 17)
        self.assertEqual(sum(f.sent for f in friends), 17)
        self.assertEqual(sum(f.balance for f in friends), 0)
        by_name = {f.name: f for f in friends}
        self.assertEqual((by_name["活跃示例甲"].received, by_name["活跃示例甲"].sent), (6, 4))
        self.assertEqual(by_name["DemoUser#1234"].balance, -1)
        self.assertEqual(by_name["休眠示例甲"].balance, 1)
        self.assertIsNone(by_name["活跃示例甲"].last_exchange)
        self.assertIn("备忘录示例", self.store.setting("memo"))
        self.assertFalse(self.store.entries())
        self.assertEqual(source.read_bytes(), before)

    def test_parser_preserves_names_and_annotations(self):
        data = parse_legacy(
            "##示例博士#123456 1111\n@示例玩家66 111\n过期线索：7\n=====\nExample Friend11\n=====\n备忘1"
        )
        self.assertEqual(len(data.friends), 3)
        self.assertEqual(
            (data.friends[0].name, data.friends[0].received, data.friends[0].sent), ("示例博士#123456", 4, 6)
        )
        self.assertEqual(data.friends[1].received, 4)
        self.assertFalse(data.friends[2].inactive)
        self.assertIn("备忘1", data.notes)
        with self.assertRaises(ValueError):
            parse_legacy("重复1\n重复11")
        with self.assertRaises(ValueError):
            parse_legacy("只有备注")

    def test_entries_undo_and_reopen(self):
        fid = self.store.save_friend("中文好友", opening_received=4, opening_sent=7)
        self.store.add_entry(fid, "receive", 3)
        self.store.add_entry(fid, "send", 2)
        self.store.add_entry(fid, "pair", 5)
        friend = self.store.friend(fid)
        self.assertEqual((friend.received, friend.sent, friend.balance), (12, 14, -2))
        self.store.undo_last_entry()
        self.assertEqual((self.store.friend(fid).received, self.store.friend(fid).sent), (7, 9))
        self.store.close()
        self.store = Store(self.path, auto_backup=False)
        self.assertEqual(self.store.friend(fid).balance, -2)
        self.assertEqual(sum(e["voided"] for e in self.store.entries()), 1)

    def test_days_boundary_and_legacy_undo(self):
        self.store.import_legacy(parse_legacy("@原不活跃11\n====\n原活跃111"))
        friends = self.store.list_friends()
        old = next(f for f in friends if f.name == "原不活跃")
        active = next(f for f in friends if f.name == "原活跃")
        today = now().date()
        self.assertTrue(old.is_inactive())
        self.assertFalse(active.is_inactive(on=today + timedelta(days=30)))
        self.assertTrue(active.is_inactive(on=today + timedelta(days=31)))
        eid = self.store.add_entry(old.id, "receive")
        self.assertFalse(self.store.friend(old.id).is_inactive())
        self.store.void_entry(eid)
        self.assertTrue(self.store.friend(old.id).is_inactive())
        self.store.add_entry(old.id, "receive", occurred_at=now() - timedelta(days=50))
        self.assertTrue(self.store.friend(old.id).is_inactive())

    def test_manual_flags_are_independent_and_sticky(self):
        fid = self.store.save_friend("好友", manual_inactive=True, relationship_lost=True)
        self.store.add_entry(fid, "receive")
        self.assertEqual(self.store.friend(fid).inactivity_reason(), "好友关系已丢失")
        self.store.set_flags(fid, relationship_lost=False)
        self.assertEqual(self.store.friend(fid).inactivity_reason(), "手动设为不活跃")
        self.store.set_flags(fid, manual_inactive=False)
        self.assertFalse(self.store.friend(fid).is_inactive())
        self.store.set_flags(fid, archived=True)
        with self.assertRaises(ValueError):
            self.store.add_entry(fid, "send")
        self.store.set_flags(fid, archived=False)
        self.assertEqual(self.store.friend(fid).received, 1)

    def test_rename_and_opening_correction_do_not_refresh_activity(self):
        fid = self.store.save_friend("旧名")
        self.store.add_entry(fid, "send", occurred_at=now() - timedelta(days=40))
        before = self.store.friend(fid).last_exchange
        self.store.save_friend("新名", friend_id=fid, opening_received=8, note="更新备注")
        friend = self.store.friend(fid)
        self.assertEqual(friend.last_exchange, before)
        self.assertTrue(friend.is_inactive())
        self.assertEqual(self.store.entries(fid)[0]["name"], "新名")

    def test_backup_restore_includes_memo_flags_and_history(self):
        fid = self.store.save_friend("好友", uid="123", relationship_lost=True)
        self.store.add_entry(fid, "pair", 3)
        self.store.set_setting("memo", "第一行\n第二行 🌱")
        self.store.set_setting("inactivity_days", "45")
        backup = self.store.backup()
        self.store.add_entry(fid, "receive", 9)
        self.store.set_setting("memo", "后来修改")
        safety = self.store.restore(backup)
        self.assertTrue(safety.exists())
        self.assertEqual(self.store.setting("memo"), "第一行\n第二行 🌱")
        self.assertEqual(self.store.threshold, 45)
        self.assertEqual(self.store.friend(fid).received, 3)
        self.assertTrue(self.store.friend(fid).relationship_lost)
        self.assertEqual(len(self.store.entries()), 1)
        other = Store(safety, auto_backup=False)
        self.assertEqual(other.friend(fid).received, 12)
        other.close()

    def test_invalid_restore_and_failed_import_are_atomic(self):
        fid = self.store.save_friend("已有好友")
        with self.assertRaises(ValueError):
            self.store.import_legacy(parse_legacy("新好友1\n已有好友11"))
        self.assertEqual(len(self.store.list_friends()), 1)
        invalid = Path(self.temp.name) / "invalid.db"
        with closing(sqlite3.connect(invalid)) as conn:
            conn.execute("CREATE TABLE unrelated(id INTEGER)")
            conn.commit()
        with self.assertRaises(ValueError):
            self.store.restore(invalid)
        self.assertEqual(self.store.friend(fid).name, "已有好友")
        with self.assertRaises(ValueError):
            self.store.backup(self.path)

    def test_automatic_backup_happens_once_per_session(self):
        self.store.auto_backup = True
        fid = self.store.save_friend("好友")
        self.store.add_entry(fid, "receive")
        self.store.set_setting("memo", "备忘")
        self.assertEqual(len(list(self.store.backup_dir.glob("auto-*.sqlite3"))), 1)

    def test_csv_unicode_formula_names_and_nonnegative_quantities(self):
        fid = self.store.save_friend("=中文", uid="123", note="@备注")
        self.store.add_entry(fid, "receive", 2)
        path = Path(self.temp.name) / "统计.csv"
        self.store.export_csv(path)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[1][0], "'=中文")
        self.assertEqual(rows[1][2:5], ["2", "0", "2"])
        for quantity in [0, -1, 1.5, True, 100000]:
            with self.assertRaises(ValueError):
                self.store.add_entry(fid, "send", quantity)
        with self.assertRaises(ValueError):
            self.store.add_entry(fid, "send", occurred_at=now() + timedelta(days=1))
        self.assertEqual(self.store.friend(fid).sent, 0)


if __name__ == "__main__":
    unittest.main()
