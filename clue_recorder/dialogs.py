from __future__ import annotations

import sqlite3

from PySide6.QtCore import QDate, QDateTime, Qt, QTime
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .domain import Friend, LegacyData, now, timestamp
from .storage import Store

KIND_NAMES = {"receive": "收到", "send": "送出", "pair": "互送一轮"}


def label(text: str, name: str = "muted") -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setWordWrap(True)
    return widget


def buttons(dialog: QDialog, *, save_text: str = "保存") -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Save).setText(save_text)
    box.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


def number(value: int = 0) -> QSpinBox:
    widget = QSpinBox()
    widget.setRange(0, 2_000_000_000)
    widget.setValue(value)
    widget.setGroupSeparatorShown(True)
    return widget


class EntryDialog(QDialog):
    def __init__(self, friend: Friend, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"记录往来 · {friend.name}")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(label(friend.name, "sectionTitle"))
        layout.addWidget(label("互送一轮会让收到、送出各增加相同数量。"))
        form = QFormLayout()
        form.setSpacing(12)
        self.kind = QComboBox()
        for key, title in KIND_NAMES.items():
            self.kind.addItem(title, key)
        self.quantity = number(1)
        self.quantity.setRange(1, 99999)
        current = now()
        self.when = QDateTimeEdit(
            QDateTime(
                QDate(current.year, current.month, current.day),
                QTime(current.hour, current.minute, current.second),
            )
        )
        self.when.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.when.setCalendarPopup(True)
        self.note = QLineEdit()
        self.note.setPlaceholderText("可选，例如：补录昨天收到的线索")
        form.addRow("方向", self.kind)
        form.addRow("数量／轮数", self.quantity)
        form.addRow("发生时间（北京时间）", self.when)
        form.addRow("备注", self.note)
        layout.addLayout(form)
        layout.addWidget(label("活跃时间按实际发生日期计算；补录旧账不会刷新成今天。"))
        layout.addWidget(buttons(self, save_text="记入账本"))

    def values(self) -> dict:
        return {
            "kind": self.kind.currentData(),
            "quantity": self.quantity.value(),
            "occurred_at": timestamp(self.when.dateTime().toPython()),
            "note": self.note.text(),
        }


class FriendDialog(QDialog):
    def __init__(self, store: Store, friend: Friend | None = None, parent=None):
        super().__init__(parent)
        self.store, self.friend = store, friend
        self.setWindowTitle(f"好友详情 · {friend.name}" if friend else "新增好友")
        self.resize(720, 660)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        if friend:
            self.summary = label(
                f"累计收到 {friend.received}   ·   累计送出 {friend.sent}   ·   差值 {friend.balance:+d}",
                "sectionTitle",
            )
            layout.addWidget(self.summary)
        tabs = QTabWidget()
        detail = QWidget()
        form = QFormLayout(detail)
        form.setSpacing(14)
        self.name = QLineEdit(friend.name if friend else "")
        self.name.setPlaceholderText("游戏里的好友昵称")
        self.uid = QLineEdit(friend.uid if friend else "")
        self.uid.setPlaceholderText("可选，用于区分同名好友")
        self.note = QPlainTextEdit(friend.note if friend else "")
        self.note.setMaximumHeight(85)
        self.received = number(friend.opening_received if friend else 0)
        self.sent = number(friend.opening_sent if friend else 0)
        self.manual = QCheckBox("手动放入不活跃，直到主动解除")
        self.manual.setChecked(bool(friend and friend.manual_inactive))
        self.lost = QCheckBox("好友关系已丢失（同时归入不活跃）")
        self.lost.setChecked(bool(friend and friend.relationship_lost))
        form.addRow("昵称", self.name)
        form.addRow("UID", self.uid)
        form.addRow("备注", self.note)
        form.addRow("期初收到", self.received)
        form.addRow("期初送出", self.sent)
        form.addRow("", label("期初数量是导入或开始记账前的累计数量。日常往来请用“收到／送出”按钮。"))
        form.addRow("状态", self.manual)
        form.addRow("", self.lost)
        if friend:
            self.recent_label = label(
                friend.last_exchange[:19].replace("T", " ") if friend.last_exchange else "历史日期未知／尚无新流水"
            )
            form.addRow("最近往来", self.recent_label)
            form.addRow("开始观察", label(friend.observed_since[:10]))
            if friend.source_line:
                source = QPlainTextEdit(friend.source_line)
                source.setReadOnly(True)
                source.setMaximumHeight(65)
                form.addRow("原始记录", source)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(detail)
        tabs.addTab(scroll, "基本信息")
        if friend:
            history = QWidget()
            history_layout = QVBoxLayout(history)
            history_layout.addWidget(label("旧文本作为期初数量保存；下表显示启用工具后记录的往来。"))
            self.history = QTableWidget(0, 5)
            self.history.setHorizontalHeaderLabels(["发生时间", "方向", "数量", "备注", "状态"])
            self.history.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.history.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            self.history.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.history.verticalHeader().hide()
            self.history.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            self.history.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
            history_layout.addWidget(self.history)
            cancel_entry = QPushButton("作废选中记录")
            cancel_entry.clicked.connect(self.void_selected)
            history_layout.addWidget(cancel_entry)
            tabs.addTab(history, "往来记录")
            self.load_history()
        layout.addWidget(tabs)
        layout.addWidget(buttons(self))

    def load_history(self):
        rows = self.store.entries(self.friend.id)
        self.history.setRowCount(len(rows))
        for row, item in enumerate(rows):
            values = [
                item["occurred_at"][:19].replace("T", " "),
                KIND_NAMES[item["kind"]],
                str(item["quantity"]),
                item["note"],
                "已撤销" if item["voided"] else "有效",
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.ItemDataRole.UserRole, item["id"])
                if item["voided"]:
                    cell.setForeground(QColor("#9ca8b5"))
                self.history.setItem(row, column, cell)

    def void_selected(self):
        row = self.history.currentRow()
        if row < 0:
            return
        if (
            QMessageBox.question(
                self,
                "作废记录",
                "作废后会重新计算数量和活跃状态，原流水仍保留。继续吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self.store.void_entry(self.history.item(row, 0).data(Qt.ItemDataRole.UserRole))
            self.load_history()
            friend = self.store.friend(self.friend.id)
            self.summary.setText(
                f"累计收到 {friend.received}   ·   累计送出 {friend.sent}   ·   差值 {friend.balance:+d}"
            )
            self.recent_label.setText(
                friend.last_exchange[:19].replace("T", " ") if friend.last_exchange else "历史日期未知／尚无新流水"
            )
            self.parent().refresh()
            self.setWindowTitle(f"好友详情 · {friend.name}（流水已更新）")
        except (ValueError, OSError, sqlite3.Error) as error:
            QMessageBox.warning(self, "无法作废", str(error))

    def accept(self):
        try:
            self.friend_id = self.store.save_friend(
                self.name.text(),
                self.uid.text(),
                self.note.toPlainText(),
                friend_id=self.friend.id if self.friend else None,
                opening_received=self.received.value(),
                opening_sent=self.sent.value(),
                manual_inactive=self.manual.isChecked(),
                relationship_lost=self.lost.isChecked(),
            )
        except (ValueError, OSError, sqlite3.Error) as error:
            QMessageBox.warning(self, "无法保存", str(error))
            return
        super().accept()


class ImportDialog(QDialog):
    def __init__(self, data: LegacyData, parent=None):
        super().__init__(parent)
        self.setWindowTitle("旧文本导入预览")
        self.resize(820, 620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        inactive = sum(f.inactive for f in data.friends)
        layout.addWidget(
            label(
                f"共 {len(data.friends)} 位好友 · 活跃 {len(data.friends) - inactive} · 不活跃 {inactive}",
                "sectionTitle",
            )
        )
        layout.addWidget(label("@ 表示对方多给；# 表示我多给；每个尾部 1 表示一轮互送。请核对昵称末尾的数字。"))
        table = QTableWidget(len(data.friends), 6)
        table.setHorizontalHeaderLabels(["行号", "好友", "收到", "送出", "差值", "初始分组"])
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().hide()
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for row, friend in enumerate(data.friends):
            for col, value in enumerate(
                [
                    friend.line_number,
                    friend.name,
                    friend.received,
                    friend.sent,
                    f"{friend.received - friend.sent:+d}",
                    "不活跃" if friend.inactive else "活跃",
                ]
            ):
                table.setItem(row, col, QTableWidgetItem(str(value)))
        layout.addWidget(table)
        layout.addWidget(label("历史日期保持未知；活跃好友从导入日起观察。不活跃分组保留。其他文字保存到总备忘录。"))
        if data.warnings:
            warnings = QPlainTextEdit("\n".join(data.warnings))
            warnings.setReadOnly(True)
            warnings.setMaximumHeight(80)
            layout.addWidget(warnings)
        layout.addWidget(buttons(self, save_text="确认导入"))
