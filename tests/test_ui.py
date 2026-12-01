from __future__ import annotations

import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QStyle, QStyleOptionSpinBox

from clue_recorder.dialogs import EntryDialog, FriendDialog, ImportDialog
from clue_recorder.domain import now
from clue_recorder.legacy import parse_legacy
from clue_recorder.storage import Store
from clue_recorder.style import apply_theme
from clue_recorder.window import MainWindow


class UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="clue-ui-")
        self.path = Path(self.temp.name) / "data" / "clues.sqlite3"
        self.store = Store(self.path, auto_backup=False)
        self.data = parse_legacy("@旧好友11\n=====\n@@好友乙111\n好友甲11")
        self.store.import_legacy(self.data)
        self.window = MainWindow(self.store)
        self.window.show()
        self.app.processEvents()
        self.ids = {f.name: f.id for f in self.store.list_friends()}

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self.temp.cleanup()

    def test_grouping_stable_selection_quick_entry_and_undo(self):
        self.assertEqual(self.window._row_ids, [self.ids[n] for n in ["好友乙", "好友甲", "旧好友"]])
        fid = self.ids["好友乙"]
        self.window.select_friend(fid)
        for _ in range(3):
            self.window.send_button.click()
        self.window.refresh()
        self.assertEqual(self.window.selected_id(), fid)
        self.assertEqual(self.store.friend(fid).balance, -1)
        self.assertEqual(self.window._row_ids[:2], [self.ids["好友甲"], fid])
        self.window.undo_button.click()
        self.assertEqual(self.store.friend(fid).balance, 0)
        self.window.pair_button.click()
        self.assertEqual((self.store.friend(fid).received, self.store.friend(fid).sent), (6, 6))

    def test_table_space_density_and_statistics(self):
        self.window.resize(1160, 850)
        self.app.processEvents()
        self.assertGreaterEqual(self.window.table.viewport().height(), 500)
        self.assertEqual([w.text() for w in self.window.stat_values], ["2", "1", "10", "7"])
        fid = self.ids["好友乙"]
        self.window.select_friend(fid)
        row = self.window.table.currentRow()
        self.assertEqual(self.window.table.rowHeight(row), 32)
        self.window.compact.setChecked(False)
        self.assertEqual(self.window.selected_id(), fid)
        self.assertEqual(self.window.table.rowHeight(self.window.table.currentRow()), 43)
        self.window.resize(920, 640)
        self.app.processEvents()
        self.assertGreaterEqual(self.window.table.viewport().height(), 280)

    def test_positive_rows_render_across_stripes_and_selection(self):
        extra = self.store.save_friend("正差值示例", opening_received=1)
        negative = self.store.save_friend("负差值示例", opening_sent=1)
        self.window.refresh()
        table = self.window.table

        def backgrounds(friend_id):
            self.window.select_friend(friend_id)
            row = table.currentRow()
            table.scrollToItem(table.item(row, 0))
            table.clearSelection()
            self.app.processEvents()
            image = table.viewport().grab().toImage()
            scale = image.devicePixelRatio()
            return [
                image.pixelColor(
                    round((table.visualItemRect(table.item(row, column)).left() + 4) * scale),
                    round(table.visualItemRect(table.item(row, column)).center().y() * scale),
                ).name()
                for column in range(table.columnCount())
            ]

        for friend_id in [self.ids["好友乙"], extra, self.ids["旧好友"]]:
            self.assertEqual(backgrounds(friend_id), ["#edf8f1"] * 7)
        for friend_id in [self.ids["好友甲"], negative]:
            self.assertNotIn("#edf8f1", backgrounds(friend_id))
        self.window.select_friend(extra)
        self.app.processEvents()
        rect = table.visualItemRect(table.item(table.currentRow(), 0))
        image = table.viewport().grab().toImage()
        scale = image.devicePixelRatio()
        selected = image.pixelColor(round((rect.left() + 4) * scale), round(rect.center().y() * scale)).name()
        self.assertEqual(selected, "#cfe8e1")
        self.assertIn("原记录不活跃", self.store.friend(self.ids["旧好友"]).inactivity_reason())

    def test_positive_rows_update_after_exchange_undo_and_opening_correction(self):
        friend_id = self.ids["好友甲"]
        self.window.select_friend(friend_id)

        def is_highlighted():
            self.window.select_friend(friend_id)
            cell = self.window.table.item(self.window.table.currentRow(), 0)
            return cell.background().style() != Qt.BrushStyle.NoBrush

        self.assertFalse(is_highlighted())
        self.window.receive_button.click()
        self.assertTrue(is_highlighted())
        self.window.pair_button.click()
        self.assertTrue(is_highlighted())
        self.window.send_button.click()
        self.assertFalse(is_highlighted())
        self.window.undo_button.click()
        self.assertTrue(is_highlighted())
        self.window.send_button.click()
        self.window.send_button.click()
        self.assertLess(self.store.friend(friend_id).balance, 0)
        self.assertFalse(is_highlighted())
        self.store.save_friend("好友甲", friend_id=friend_id, opening_received=5, opening_sent=2)
        self.window.refresh()
        self.assertTrue(is_highlighted())

    def test_filters_collapse_and_lost_relationship(self):
        self.window.collapse.setChecked(True)
        self.assertNotIn(self.ids["旧好友"], self.window._row_ids)
        self.window.filter.setCurrentIndex(2)
        self.assertEqual(self.window._row_ids, [self.ids["旧好友"]])
        self.window.change_flags(self.ids["好友乙"], relationship_lost=True)
        self.window.filter.setCurrentIndex(3)
        self.assertEqual(self.window._row_ids, [self.ids["好友乙"]])
        self.window.search.setText("不存在")
        self.assertEqual(self.window._row_ids, [])
        self.assertFalse(self.window.receive_button.isEnabled())

    def test_memo_autosaves_and_preserves_plain_text(self):
        self.window.tabs.setCurrentWidget(self.window.memo_tab)
        text = "任意备忘录\n@不会被解析为好友 #标签\n<script>只是文字</script> 🌱"
        self.window.memo.setPlainText(text)
        self.assertTrue(self.window._memo_dirty)
        QTest.qWait(750)
        self.assertFalse(self.window._memo_dirty)
        self.assertEqual(self.store.setting("memo"), text)
        self.window.memo.setPlainText(text + "\n关闭前的一行")
        self.window.flush_memo()
        self.assertEqual(self.store.setting("memo"), text + "\n关闭前的一行")

    def test_recent_entries_all_friends_order_and_read_only(self):
        recent = self.window.recent_tab
        self.window.tabs.setCurrentWidget(recent)
        self.assertEqual(recent.table.rowCount(), 0)
        self.assertIn("暂无往来记录", recent.summary.text())
        first, second = self.ids["好友乙"], self.ids["旧好友"]
        occurred = now() - timedelta(days=2)
        older = self.store.add_entry(first, "receive", 3, occurred_at=occurred - timedelta(days=1))
        revoked = self.store.add_entry(second, "send", 4, occurred_at=occurred)
        pair = self.store.add_entry(first, "pair", 2, occurred_at=occurred)
        self.store.void_entry(revoked)
        self.store.set_flags(second, archived=True)
        before = list(self.store.conn.iterdump())
        recent.reload()
        table = recent.table
        ids = [table.item(row, 0).data(Qt.ItemDataRole.UserRole)[0] for row in range(table.rowCount())]
        self.assertEqual(ids, [pair, revoked, older])
        self.assertEqual(table.item(1, 1).text(), "旧好友")
        self.assertEqual(table.item(0, 4).text(), "2 轮")
        self.assertEqual(table.item(1, 6).text(), "已撤销")
        self.assertIn("录入时间", table.item(2, 0).toolTip())
        self.assertIn("收到 5 条 · 送出 2 条", recent.summary.text())
        self.assertEqual(list(self.store.conn.iterdump()), before)

    def test_recent_entries_filters_are_independent_of_ledger(self):
        first, second = self.ids["好友乙"], self.ids["好友甲"]
        self.store.save_friend("好友乙", uid="DEMO-ONE", friend_id=first)
        received = self.store.add_entry(first, "receive", 3, note="核对这笔补录")
        self.store.add_entry(second, "send", 2)
        revoked = self.store.add_entry(first, "pair", 1)
        self.store.void_entry(revoked)
        self.window.search.setText("不存在的好友")
        recent = self.window.recent_tab
        self.window.tabs.setCurrentWidget(recent)
        before = list(self.store.conn.iterdump())
        self.assertEqual(recent.table.rowCount(), 3)
        recent.search.setText("demo-one")
        self.assertEqual(recent.table.rowCount(), 2)
        recent.kind.setCurrentIndex(recent.kind.findData("pair"))
        self.assertEqual(recent.table.rowCount(), 1)
        recent.include_voided.setChecked(False)
        self.assertEqual(recent.table.rowCount(), 0)
        recent.kind.setCurrentIndex(0)
        recent.search.setText("这笔补录")
        self.assertEqual(recent.table.rowCount(), 1)
        self.assertEqual(recent.table.item(0, 0).data(Qt.ItemDataRole.UserRole)[0], received)
        self.window.focus_search()
        self.assertIs(self.window.tabs.currentWidget(), recent)
        self.assertEqual(list(self.store.conn.iterdump()), before)

    def test_recent_entries_refresh_after_record_undo_and_open_correct_friend(self):
        first, second = self.ids["好友乙"], self.ids["好友甲"]
        recent = self.window.recent_tab
        self.window.select_friend(first)
        self.window.receive_button.click()
        self.assertEqual(recent.table.rowCount(), 1)
        self.assertEqual(recent.table.item(0, 6).text(), "有效")
        self.window.undo_button.click()
        self.assertEqual(recent.table.rowCount(), 1)
        self.assertEqual(recent.table.item(0, 6).text(), "已撤销")
        self.store.add_entry(second, "send", 2)
        self.window.tabs.setCurrentWidget(recent)
        self.assertEqual(recent.table.rowCount(), 2)
        with patch("clue_recorder.window.FriendDialog") as dialog:
            recent.table.itemDoubleClicked.emit(recent.table.item(0, 1))
            self.assertEqual(dialog.call_args.args[1].id, second)
            dialog.return_value.exec.assert_called_once()
        self.assertEqual(self.window.selected_id(), first)

    def test_detail_edits_flags_and_opening_without_new_history(self):
        friend = self.store.friend(self.ids["好友甲"])
        dialog = FriendDialog(self.store, friend, self.window)
        dialog.name.setText("改名后的好友")
        dialog.lost.setChecked(True)
        dialog.manual.setChecked(True)
        dialog.received.setValue(12)
        dialog.accept()
        self.window.refresh()
        friend = self.store.friend(friend.id)
        self.assertEqual(friend.name, "改名后的好友")
        self.assertEqual(friend.received, 12)
        self.assertTrue(friend.relationship_lost and friend.manual_inactive)
        self.assertIsNone(friend.last_exchange)
        self.assertEqual(self.store.entries(friend.id), [])
        preview = ImportDialog(self.data, self.window)
        preview.show()
        self.app.processEvents()
        preview.close()
        dialog.deleteLater()
        preview.deleteLater()

    def test_void_entry_refreshes_detail_summary_and_activity(self):
        fid = self.ids["旧好友"]
        self.store.add_entry(fid, "receive", 4)
        dialog = FriendDialog(self.store, self.store.friend(fid), self.window)
        self.assertIn("累计收到 7", dialog.summary.text())
        dialog.history.selectRow(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            dialog.void_selected()
        self.assertIn("累计收到 3", dialog.summary.text())
        self.assertIn("历史日期未知", dialog.recent_label.text())
        self.assertTrue(self.store.friend(fid).is_inactive())
        dialog.deleteLater()

    def test_spin_buttons_render_visible_arrows_and_change_quantity(self):
        dialog = EntryDialog(self.store.friend(self.ids["好友甲"]), self.window)
        dialog.show()
        self.app.processEvents()
        spin = dialog.quantity
        option = QStyleOptionSpinBox()
        spin.initStyleOption(option)
        up = spin.style().subControlRect(QStyle.ComplexControl.CC_SpinBox, option, QStyle.SubControl.SC_SpinBoxUp, spin)
        down = spin.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox, option, QStyle.SubControl.SC_SpinBoxDown, spin
        )
        self.assertGreaterEqual(up.width(), 20)
        self.assertGreaterEqual(up.height(), 14)
        image = spin.grab().toImage()
        for rect in [up, down]:
            center = rect.center()
            dark_pixels = sum(
                image.pixelColor(x, y).lightness() < 170
                for x in range(center.x() - 5, center.x() + 6)
                for y in range(center.y() - 4, center.y() + 5)
            )
            self.assertGreater(dark_pixels, 8, "The arrow glyph must be visibly rendered")
        QTest.mouseClick(spin, Qt.MouseButton.LeftButton, pos=up.center())
        self.assertEqual(spin.value(), 2)
        QTest.mouseClick(spin, Qt.MouseButton.LeftButton, pos=down.center())
        self.assertEqual(spin.value(), 1)
        dialog.close()
        dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
