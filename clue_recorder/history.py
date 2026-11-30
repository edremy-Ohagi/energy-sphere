from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .dialogs import KIND_NAMES, label
from .storage import Store


class RecentEntriesTab(QWidget):
    friend_requested = Signal(int)

    def __init__(self, store: Store, parent=None):
        super().__init__(parent)
        self.store = store
        self._entries: list[dict] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(8)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索好友昵称、UID 或流水备注…   Ctrl+F")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filters)
        filters.addWidget(self.search, 1)
        self.kind = QComboBox()
        for title, value in [("全部方向", ""), *[(name, key) for key, name in KIND_NAMES.items()]]:
            self.kind.addItem(title, value)
        self.kind.currentIndexChanged.connect(self.apply_filters)
        filters.addWidget(self.kind)
        self.include_voided = QCheckBox("显示已撤销")
        self.include_voided.setChecked(True)
        self.include_voided.toggled.connect(self.apply_filters)
        filters.addWidget(self.include_voided)
        refresh = QPushButton("刷新记录")
        refresh.clicked.connect(self.reload)
        filters.addWidget(refresh)
        layout.addLayout(filters)
        layout.addWidget(label("全部好友（含不活跃、已归档） · 按发生时间从新到旧 · 双击查看好友详情"))
        self.table = QTableWidget(0, 7)
        self.table.setObjectName("recentEntriesTable")
        self.table.setHorizontalHeaderLabels(["发生时间（北京）", "好友", "UID", "方向", "数量", "备注", "状态"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        for column, width in [(0, 176), (1, 150), (2, 110), (3, 94), (4, 85), (6, 85)]:
            self.table.setColumnWidth(column, width)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.itemDoubleClicked.connect(
            lambda item: self.friend_requested.emit(item.data(Qt.ItemDataRole.UserRole)[1])
        )
        layout.addWidget(self.table, 1)
        self.summary = label("")
        layout.addWidget(self.summary)
        layout.addWidget(label("互送数量以轮计，双方各增加相同条数；旧文本期初数量不生成流水。悬停可查看录入时间。"))

    def reload(self):
        self.set_entries(self.store.entries())

    def set_entries(self, entries: list[dict]):
        self._entries = entries
        self.apply_filters()

    def apply_filters(self, *_args):
        selected = self.table.item(self.table.currentRow(), 0)
        selected_id = selected.data(Qt.ItemDataRole.UserRole)[0] if selected else None
        scroll = self.table.verticalScrollBar().value()
        query = self.search.text().strip().casefold()
        kind = self.kind.currentData()
        rows = [
            entry
            for entry in self._entries
            if (not kind or entry["kind"] == kind)
            and (self.include_voided.isChecked() or not entry["voided"])
            and (not query or query in f"{entry['name']} {entry['uid']} {entry['note']}".casefold())
        ]
        self.table.clearContents()
        self.table.setRowCount(len(rows))
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        received = sent = 0
        for row, entry in enumerate(rows):
            values = [
                entry["occurred_at"][:19].replace("T", " "),
                entry["name"],
                entry["uid"] or "—",
                KIND_NAMES[entry["kind"]],
                f"{entry['quantity']} 轮" if entry["kind"] == "pair" else f"{entry['quantity']} 条",
                entry["note"],
                "已撤销" if entry["voided"] else "有效",
            ]
            tooltip = (
                f"流水 #{entry['id']} · {entry['name']}\n"
                f"发生时间：{values[0]}（北京时间）\n"
                f"录入时间：{entry['created_at'][:19].replace('T', ' ')}（北京时间）\n{entry['note']}"
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setData(Qt.ItemDataRole.UserRole, (entry["id"], entry["friend_id"]))
                cell.setToolTip(tooltip)
                if column in (3, 4, 6):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if entry["voided"]:
                    cell.setForeground(QColor("#8592a1"))
                self.table.setItem(row, column, cell)
            if entry["id"] == selected_id:
                self.table.selectRow(row)
            if not entry["voided"]:
                received += entry["quantity"] if entry["kind"] in ("receive", "pair") else 0
                sent += entry["quantity"] if entry["kind"] in ("send", "pair") else 0
        self.table.verticalScrollBar().setValue(scroll)
        if not self._entries:
            self.summary.setText("暂无往来记录。记入收到、送出或互送后，会在这里显示。")
        else:
            self.summary.setText(
                f"匹配 {len(rows)} 笔 / 全部 {len(self._entries)} 笔 · 当前筛选有效记录：收到 {received} 条 · 送出 {sent} 条"
            )
