from __future__ import annotations

import logging
from functools import wraps
from pathlib import Path

from PySide6.QtCore import QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, __version__
from .dialogs import EntryDialog, FriendDialog, ImportDialog, KIND_NAMES, label
from .domain import Friend, now
from .history import RecentEntriesTab
from .legacy import read_legacy
from .storage import Store
from .style import POSITIVE_ROW_COLOR


def guarded(method):
    @wraps(method)
    def invoke(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception as error:
            logging.exception("操作失败: %s", method.__name__)
            QMessageBox.warning(self, "操作未完成", str(error))
            return None

    return invoke


def button(text, callback, *, name="", tip=""):
    widget = QPushButton(text)
    if name:
        widget.setObjectName(name)
    if tip:
        widget.setToolTip(tip)
    widget.clicked.connect(lambda _checked=False: callback())
    return widget


class FriendItemDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        # A stylesheet item border suppresses Qt's per-item background brush.
        painter.save()
        painter.setPen(QColor("#eef2f6"))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.restore()


class MainWindow(QMainWindow):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.setWindowTitle(APP_NAME)
        self.resize(1160, 850)
        self.setMinimumSize(920, 640)
        self.sort_column, self.sort_desc = 4, True
        self._row_ids: list[int] = []
        self._friends: dict[int, Friend] = {}
        self._memo_dirty = False
        self._date = now().date()
        self.memo_timer = QTimer(self)
        self.memo_timer.setSingleShot(True)
        self.memo_timer.setInterval(600)
        self.memo_timer.timeout.connect(self.save_memo)
        self.sort_timer = QTimer(self)
        self.sort_timer.setSingleShot(True)
        self.sort_timer.setInterval(1200)
        self.sort_timer.timeout.connect(self.finish_sort)
        daily = QTimer(self)
        daily.timeout.connect(self.date_changed)
        daily.start(30_000)

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(20, 12, 20, 8)
        layout.setSpacing(8)
        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(label(APP_NAME, "title"))
        header.addLayout(titles, 1)
        header.addWidget(button("＋ 新增好友", self.add_friend, name="primary", tip="Ctrl+N"))
        self.tools = QPushButton("备份与设置")
        menu = QMenu(self)
        for title, callback in [
            ("导入 Ar.txt／旧文本…", self.import_legacy),
            ("导出好友统计 CSV…", self.export_csv),
            ("创建完整备份…", self.make_backup),
            ("从完整备份恢复…", self.restore_backup),
            ("打开数据文件夹", self.open_data_folder),
            ("设置不活跃天数…", self.set_threshold),
            ("关于与使用提示", self.about),
        ]:
            menu.addAction(title).triggered.connect(lambda _checked=False, fn=callback: fn())
        self.tools.setMenu(menu)
        header.addWidget(self.tools)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        summary = QFrame()
        summary.setObjectName("summaryStrip")
        stats = QHBoxLayout(summary)
        stats.setContentsMargins(12, 4, 12, 4)
        stats.setSpacing(8)
        self.stat_values = []
        for title in ["活跃好友", "不活跃好友", "累计收到", "累计送出"]:
            if self.stat_values:
                divider = label("·")
                stats.addWidget(divider)
            stats.addWidget(label(title))
            value = label("0", "statValue")
            stats.addWidget(value)
            self.stat_values.append(value)
        summary.setToolTip("全部未归档好友的累计统计，不受搜索条件影响。")
        self.tabs.setCornerWidget(summary, Qt.Corner.TopRightCorner)

        self.ledger_tab = QWidget()
        ledger = QVBoxLayout(self.ledger_tab)
        ledger.setContentsMargins(0, 8, 0, 0)
        ledger.setSpacing(8)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索好友昵称、UID 或备注…   Ctrl+F")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda: self.refresh())
        self.filter = QComboBox()
        for title, value in [
            ("全部好友", "all"),
            ("仅活跃", "active"),
            ("仅不活跃", "inactive"),
            ("好友关系已丢失", "lost"),
            ("已归档", "archived"),
        ]:
            self.filter.addItem(title, value)
        self.filter.setItemData(
            4, "归档会移出常用列表与顶部统计，保留全部记录，可在此筛选后恢复。", Qt.ItemDataRole.ToolTipRole
        )
        self.filter.currentIndexChanged.connect(lambda: self.refresh())
        self.collapse = QCheckBox("折叠不活跃")
        self.collapse.setChecked(self.store.setting("collapse_inactive") == "1")
        self.collapse.toggled.connect(self.toggle_collapse)
        self.compact = QCheckBox("紧凑行距")
        self.compact.setChecked(self.store.setting("compact_rows", "1") == "1")
        self.compact.toggled.connect(self.toggle_compact)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.filter)
        filters.addWidget(self.collapse)
        filters.addWidget(self.compact)
        filters.addWidget(button("刷新排序", self.refresh))
        ledger.addLayout(filters)
        self.rule_hint = label("")

        self.table = QTableWidget(0, 7)
        self.table.setObjectName("friendTable")
        self.table.setItemDelegate(FriendItemDelegate(self.table))
        self.table.setHorizontalHeaderLabels(["好友", "UID", "累计收到", "累计送出", "差值 ↓", "最近往来", "状态"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in [(1, 110), (2, 92), (3, 92), (4, 95), (5, 160), (6, 150)]:
            self.table.setColumnWidth(column, width)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().sectionClicked.connect(self.change_sort)
        self.table.itemSelectionChanged.connect(self.update_selection)
        self.table.itemDoubleClicked.connect(lambda _item: self.edit_friend())
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.context_menu)
        ledger.addWidget(self.table, 1)
        self.result_hint = label("")
        self.result_hint.setWordWrap(False)
        self.rule_hint.setWordWrap(False)
        information = QHBoxLayout()
        information.addWidget(self.result_hint)
        information.addStretch()
        information.addWidget(self.rule_hint)
        ledger.addLayout(information)

        action_card = QFrame()
        action_card.setObjectName("card")
        action_layout = QVBoxLayout(action_card)
        action_layout.setContentsMargins(12, 7, 12, 9)
        action_layout.setSpacing(5)
        self.selection_hint = label("选中一位好友，开始记账", "selectionText")
        action_layout.addWidget(self.selection_hint)
        actions = QHBoxLayout()
        self.receive_button = button("收到 ＋1", lambda: self.quick_entry("receive"), name="receive")
        self.send_button = button("送出 ＋1", lambda: self.quick_entry("send"), name="send")
        self.pair_button = button("互送一轮", lambda: self.quick_entry("pair"))
        self.entry_button = button("批量／补录…", self.record_entry)
        self.detail_button = button("好友详情…", self.edit_friend)
        self.state_button = QPushButton("好友状态")
        self.state_button.clicked.connect(lambda: self.status_menu())
        self.selected_buttons = [
            self.receive_button,
            self.send_button,
            self.pair_button,
            self.entry_button,
            self.detail_button,
            self.state_button,
        ]
        for widget in self.selected_buttons:
            actions.addWidget(widget)
        actions.addStretch()
        self.undo_button = button("撤销最近一笔", self.undo_entry, tip="仅撤销收送流水；导入期初数量可在好友详情校准。")
        actions.addWidget(self.undo_button)
        action_layout.addLayout(actions)
        ledger.addWidget(action_card)
        self.tabs.addTab(self.ledger_tab, "好友账本")

        self.recent_tab = RecentEntriesTab(store)
        self.recent_tab.friend_requested.connect(self.open_friend)
        self.tabs.addTab(self.recent_tab, "近期往来")

        self.memo_tab = QWidget()
        memo_layout = QVBoxLayout(self.memo_tab)
        memo_layout.setContentsMargins(0, 8, 0, 0)
        memo_header = QHBoxLayout()
        memo_header.addWidget(label("总备忘录", "sectionTitle"))
        memo_header.addStretch()
        self.memo_status = label("已保存到本地")
        memo_header.addWidget(self.memo_status)
        memo_header.addWidget(button("立即保存", self.save_memo, tip="Ctrl+S"))
        memo_layout.addLayout(memo_header)
        memo_layout.addWidget(label("自由记录任何文字。输入停顿后自动保存，完整备份会同时包含这里的内容。"))
        self.memo = QPlainTextEdit()
        self.memo.setObjectName("globalMemo")
        self.memo.setPlaceholderText("写下想记住的事情…")
        self.memo.setPlainText(self.store.setting("memo"))
        self.memo.textChanged.connect(self.memo_changed)
        memo_layout.addWidget(self.memo, 1)
        self.memo_count = label(f"{len(self.memo.toPlainText()):,} 字")
        memo_layout.addWidget(self.memo_count)
        self.tabs.addTab(self.memo_tab, "总备忘录")
        self.tabs.currentChanged.connect(self.tab_changed)
        layout.addWidget(self.tabs, 1)

        self.statusBar().showMessage("已保存到本地 · 双击好友查看详情，右键可设置好友状态")
        self.location = QLabel(f"v{__version__}  ·  离线账本")
        self.location.setToolTip(str(store.path))
        self.statusBar().addPermanentWidget(self.location)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.focus_search)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.add_friend)
        save_shortcut = QShortcut(QKeySequence("Ctrl+S"), self.memo)
        save_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        save_shortcut.activated.connect(self.save_memo)
        self.refresh()

    def selected_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0 or not self.table.item(row, 0):
            return None
        return self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)

    def selected_friend(self) -> Friend | None:
        friend_id = self.selected_id()
        return self._friends.get(friend_id) if friend_id is not None else None

    def select_friend(self, friend_id: int):
        for row in range(self.table.rowCount()):
            if self.table.item(row, 0) and self.table.item(row, 0).data(Qt.ItemDataRole.UserRole) == friend_id:
                self.table.selectRow(row)
                return

    @guarded
    def refresh(self, *, preserve_order: bool = False):
        selected = self.selected_id()
        scroll = self.table.verticalScrollBar().value()
        friends = self.store.list_friends()
        self._friends = {f.id: f for f in friends}
        current = [f for f in friends if not f.archived]
        inactive = [f for f in current if f.is_inactive(self.store.threshold)]
        for widget, value in zip(
            self.stat_values,
            [
                len(current) - len(inactive),
                len(inactive),
                sum(f.received for f in current),
                sum(f.sent for f in current),
            ],
        ):
            widget.setText(f"{value:,}")
        self.rule_hint.setText("差值 = 收到 − 送出 · 浅绿表示对方多给，可优先回赠")
        self.rule_hint.setToolTip(f"超过 {self.store.threshold} 天无往来归入不活跃；统计不含已归档好友。")
        query = self.search.text().strip().casefold()
        mode = self.filter.currentData()
        chosen = []
        for f in friends:
            is_inactive = f.is_inactive(self.store.threshold)
            if (mode == "archived") != bool(f.archived):
                continue
            if mode == "active" and is_inactive:
                continue
            if mode == "inactive" and not is_inactive:
                continue
            if mode == "lost" and not f.relationship_lost:
                continue
            if query and query not in f"{f.name} {f.uid} {f.note}".casefold():
                continue
            chosen.append(f)
        chosen.sort(key=lambda f: (f.name.casefold(), f.id))
        keys = [
            lambda f: f.name.casefold(),
            lambda f: f.uid,
            lambda f: f.received,
            lambda f: f.sent,
            lambda f: f.balance,
            lambda f: f.last_exchange or "",
            lambda f: f.inactivity_reason(self.store.threshold),
        ]
        chosen.sort(key=keys[self.sort_column], reverse=self.sort_desc)
        if preserve_order:
            position = {fid: i for i, fid in enumerate(self._row_ids)}
            chosen.sort(key=lambda f: position.get(f.id, len(position)))
        active = [f for f in chosen if not f.is_inactive(self.store.threshold)]
        sleeping = [f for f in chosen if f.is_inactive(self.store.threshold)]
        groups = []
        if mode == "archived":
            groups.append(("已归档好友", chosen, False))
        else:
            if active:
                groups.append(("活跃好友 · 优先查看差值较大的好友", active, False))
            if sleeping:
                collapsed = self.collapse.isChecked() and mode == "all"
                groups.append(("不活跃好友 · 保留往来，统一置于底部", sleeping, collapsed))
        self.table.blockSignals(True)
        self.table.clearSpans()
        self.table.clearContents()
        count = sum(1 + (0 if collapsed else len(items)) for _, items, collapsed in groups)
        self.table.setRowCount(max(1, count))
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self._row_ids = []
        row = 0
        for title, items, collapsed in groups:
            cell = QTableWidgetItem(f"{title}  /  {len(items)} 位" + ("（已折叠）" if collapsed else ""))
            cell.setFlags(Qt.ItemFlag.ItemIsEnabled)
            cell.setBackground(QColor("#e9f0f5"))
            cell.setForeground(QColor("#577086"))
            font = QFont()
            font.setBold(True)
            cell.setFont(font)
            self.table.setItem(row, 0, cell)
            self.table.setSpan(row, 0, 1, 7)
            self.table.setRowHeight(row, 27 if self.compact.isChecked() else 34)
            row += 1
            if collapsed:
                continue
            for f in items:
                reason = f.inactivity_reason(self.store.threshold)
                if f.last_exchange:
                    recent = f.last_exchange[:10]
                else:
                    recent = "历史日期未知" if f.source_line else "尚无往来"
                values = [
                    f.name,
                    f.uid or "—",
                    f"{f.received:,}",
                    f"{f.sent:,}",
                    f"{f.balance:+d}" if f.balance else "0",
                    recent,
                    "已归档" if f.archived else reason or "活跃",
                ]
                for col, value in enumerate(values):
                    item = QTableWidgetItem(value)
                    item.setData(Qt.ItemDataRole.UserRole, f.id)
                    if f.balance > 0:
                        item.setBackground(QColor(POSITIVE_ROW_COLOR))
                    if col in (2, 3, 4):
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    if col == 4:
                        item.setForeground(
                            QColor("#0b8170" if f.balance > 0 else "#ab6619" if f.balance < 0 else "#8190a0")
                        )
                        font = QFont()
                        font.setBold(True)
                        item.setFont(font)
                    elif reason:
                        item.setForeground(QColor("#8592a1"))
                    tip = f"{f.name}\n{f.note}" if col == 0 else reason
                    if col == 5 and not f.last_exchange:
                        tip = f"历史往来日期未知；从 {f.observed_since[:10]} 开始观察。"
                    if col == 4:
                        tip = (
                            f"对方多给我 {f.balance} 条"
                            if f.balance > 0
                            else f"我多给对方 {-f.balance} 条"
                            if f.balance < 0
                            else "双方持平"
                        )
                    item.setToolTip(tip)
                    self.table.setItem(row, col, item)
                self.table.setRowHeight(row, 32 if self.compact.isChecked() else 43)
                self._row_ids.append(f.id)
                row += 1
        if not count:
            cell = QTableWidgetItem("没有匹配的好友。可以调整搜索条件，或点击右上角新增好友。")
            cell.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(0, 0, cell)
            self.table.setSpan(0, 0, 1, 7)
        if selected is not None:
            self.select_friend(selected)
        self.table.verticalScrollBar().setValue(scroll)
        self.table.blockSignals(False)
        self.result_hint.setText(f"匹配 {len(chosen)} 位好友 · 差值总和 {sum(f.balance for f in current):+d}")
        self.result_hint.setToolTip("选中好友后在下方记账；连续操作始终绑定同一位好友。")
        entries = self.store.entries()
        self.undo_button.setEnabled(any(not e["voided"] for e in entries))
        self.recent_tab.set_entries(entries)
        self.update_selection()

    def update_selection(self):
        f = self.selected_friend()
        for widget in self.selected_buttons:
            widget.setEnabled(f is not None)
        for widget in [self.receive_button, self.send_button, self.pair_button, self.entry_button]:
            widget.setEnabled(f is not None and not f.archived)
        if f:
            state = "已归档（保留历史，可恢复）" if f.archived else f.inactivity_reason(self.store.threshold) or "活跃"
            self.selection_hint.setText(f"{f.name}    ·    差值 {f.balance:+d}    ·    {state}")
        else:
            self.selection_hint.setText("选中一位好友，开始记账")

    def change_sort(self, column):
        self.sort_desc = not self.sort_desc if self.sort_column == column else column in (2, 3, 4, 5)
        self.sort_column = column
        titles = ["好友", "UID", "累计收到", "累计送出", "差值", "最近往来", "状态"]
        titles[column] += " ↓" if self.sort_desc else " ↑"
        self.table.setHorizontalHeaderLabels(titles)
        self.refresh()

    @guarded
    def toggle_collapse(self, _checked=None):
        self.store.set_setting("collapse_inactive", "1" if self.collapse.isChecked() else "0")
        self.refresh()

    @guarded
    def toggle_compact(self, _checked=None):
        self.store.set_setting("compact_rows", "1" if self.compact.isChecked() else "0")
        self.refresh()

    def finish_sort(self):
        point = self.table.viewport().mapFromGlobal(QCursor.pos())
        if self.table.viewport().rect().contains(point):
            self.sort_timer.start()
        else:
            self.refresh()

    def date_changed(self):
        if now().date() != self._date:
            self._date = now().date()
            self.refresh()

    def focus_search(self):
        if self.tabs.currentWidget() is self.recent_tab:
            search = self.recent_tab.search
        else:
            self.tabs.setCurrentWidget(self.ledger_tab)
            search = self.search
        search.setFocus()
        search.selectAll()

    @guarded
    def tab_changed(self, _index):
        if self.tabs.currentWidget() is self.recent_tab:
            self.recent_tab.reload()

    @guarded
    def add_friend(self):
        dialog = FriendDialog(self.store, parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.search.clear()
            self.filter.setCurrentIndex(0)
            self.refresh()
            self.select_friend(dialog.friend_id)
            self.statusBar().showMessage("好友已添加，已保存到本地。", 6000)

    @guarded
    def edit_friend(self):
        friend = self.selected_friend()
        if not friend:
            return
        self.open_friend(friend.id)

    @guarded
    def open_friend(self, friend_id):
        dialog = FriendDialog(self.store, self.store.friend(friend_id), self)
        dialog.exec()
        self.refresh()

    @guarded
    def quick_entry(self, kind):
        friend = self.selected_friend()
        if not friend:
            return
        self.store.add_entry(friend.id, kind)
        self.refresh(preserve_order=True)
        self.sort_timer.start()
        amount = "1 轮（双方各 1 条）" if kind == "pair" else "1 条"
        self.statusBar().showMessage(f"{friend.name} · 已记录{KIND_NAMES[kind]} {amount} · 已保存", 6000)

    @guarded
    def record_entry(self):
        friend = self.selected_friend()
        if not friend:
            return
        dialog = EntryDialog(friend, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.store.add_entry(friend.id, **dialog.values())
            self.refresh()
            self.statusBar().showMessage("往来已记入账本。", 6000)

    @guarded
    def undo_entry(self):
        row = self.store.undo_last_entry()
        self.refresh()
        self.statusBar().showMessage(
            f"已撤销最近记入的一笔：{row['name']} · {KIND_NAMES[row['kind']]} {row['quantity']}。", 7000
        )

    def context_menu(self, point):
        item = self.table.itemAt(point)
        if item and item.data(Qt.ItemDataRole.UserRole) is not None:
            self.table.selectRow(item.row())
            self.status_menu(self.table.viewport().mapToGlobal(point))

    def status_menu(self, point=None):
        friend = self.selected_friend()
        if not friend:
            return
        menu = QMenu(self)
        menu.addAction("编辑好友详情…", lambda: self.edit_friend())
        menu.addAction("复制昵称", lambda: QApplication.clipboard().setText(friend.name))
        menu.addSeparator()
        menu.addAction(
            "好友关系已恢复" if friend.relationship_lost else "标记好友关系已丢失",
            lambda: self.change_flags(friend.id, relationship_lost=not friend.relationship_lost),
        )
        menu.addAction(
            "解除手动不活跃" if friend.manual_inactive else "手动放入不活跃",
            lambda: self.change_flags(friend.id, manual_inactive=not friend.manual_inactive),
        )
        menu.addAction(
            "恢复自动判断（清除手动状态及原不活跃标记）",
            lambda: self.change_flags(friend.id, manual_inactive=False, relationship_lost=False, legacy_inactive=False),
        )
        menu.addSeparator()
        menu.addAction(
            "恢复已归档好友" if friend.archived else "归档好友（移出常用列表，可恢复）",
            lambda: self.change_flags(friend.id, archived=not friend.archived),
        )
        menu.exec(point if point is not None else self.state_button.mapToGlobal(self.state_button.rect().bottomLeft()))

    @guarded
    def change_flags(self, friend_id, **flags):
        self.store.set_flags(friend_id, **flags)
        self.refresh()
        self.statusBar().showMessage("好友状态已保存。手动状态需主动解除；自动判断仍按真实往来日期计算。", 8000)

    def memo_changed(self):
        self._memo_dirty = True
        self.memo_status.setText("正在输入…")
        self.memo_count.setText(f"{len(self.memo.toPlainText()):,} 字")
        self.memo_timer.start()

    def flush_memo(self):
        self.memo_timer.stop()
        if self._memo_dirty:
            self.store.set_setting("memo", self.memo.toPlainText())
            self._memo_dirty = False
        self.memo_status.setText("已保存到本地")

    @guarded
    def save_memo(self):
        self.flush_memo()

    @guarded
    def import_legacy(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "选择旧文本", str(self.store.path.parent.parent / "Ar.txt"), "文本文件 (*.txt);;所有文件 (*)"
        )
        if not filename:
            return
        data = read_legacy(Path(filename))
        if self.store.has_import(data.digest):
            self.statusBar().showMessage("这份文本已经导入过，已跳过，没有重复累计。", 8000)
            return
        dialog = ImportDialog(data, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.flush_memo()
        count = self.store.import_legacy(data, Path(filename).name)
        self.memo.setPlainText(self.store.setting("memo"))
        self._memo_dirty = False
        self.memo_timer.stop()
        self.memo_status.setText("已保存到本地")
        self.refresh()
        self.statusBar().showMessage(f"已导入 {count} 位好友，其他文字已保留到总备忘录。", 10000)

    @guarded
    def make_backup(self):
        self.flush_memo()
        default = self.store.backup_dir / f"manual-{now():%Y%m%d-%H%M%S}.sqlite3"
        filename, _ = QFileDialog.getSaveFileName(self, "保存完整备份", str(default), "线索账本备份 (*.sqlite3)")
        if filename:
            path = self.store.backup(Path(filename))
            self.statusBar().showMessage(f"完整备份已保存：{path}", 12000)

    @guarded
    def restore_backup(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "选择完整备份", str(self.store.backup_dir), "线索账本备份 (*.sqlite3 *.db)"
        )
        if not filename:
            return
        if (
            QMessageBox.question(
                self,
                "恢复完整备份",
                "将用所选备份恢复好友、往来和总备忘录。\n恢复前会自动保留当前数据的副本。是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.flush_memo()
        safety = self.store.restore(Path(filename))
        self.memo.setPlainText(self.store.setting("memo"))
        self._memo_dirty = False
        self.memo_timer.stop()
        self.memo_status.setText("已保存到本地")
        self.collapse.blockSignals(True)
        self.collapse.setChecked(self.store.setting("collapse_inactive") == "1")
        self.collapse.blockSignals(False)
        self.compact.blockSignals(True)
        self.compact.setChecked(self.store.setting("compact_rows", "1") == "1")
        self.compact.blockSignals(False)
        self.refresh()
        self.statusBar().showMessage(f"备份已恢复。恢复前的副本：{safety}", 14000)

    @guarded
    def export_csv(self):
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "导出好友统计",
            str(self.store.path.parent.parent / f"好友统计-{now():%Y%m%d}.csv"),
            "CSV 文件 (*.csv)",
        )
        if filename:
            self.store.export_csv(Path(filename))
            self.statusBar().showMessage("已导出全部好友统计（包含已归档好友）。完整历史请使用数据库备份。", 9000)

    @guarded
    def set_threshold(self):
        days, accepted = QInputDialog.getInt(
            self, "不活跃天数", "超过多少天没有线索往来时，自动归入不活跃？", self.store.threshold, 1, 3650
        )
        if accepted:
            self.store.set_setting("inactivity_days", str(days))
            self.refresh()

    def open_data_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.path.parent)))

    def about(self):
        QMessageBox.information(
            self,
            f"关于 {APP_NAME}",
            f"{APP_NAME} v{__version__}\n\n"
            "差值 = 收到 − 送出，正数表示对方多给。\n"
            "自动不活跃以北京时间的自然日计算，超过设定天数后沉底。\n"
            "手动不活跃、好友关系丢失会一直保留，直到主动解除。\n"
            "所有数据仅保存在本机；完整备份包含好友、流水和备忘录。\n\n"
            f"数据库：{self.store.path}\n\n本工具为玩家自用工具，与游戏官方无关。",
        )

    def closeEvent(self, event):
        try:
            self.flush_memo()
        except Exception as error:
            logging.exception("关闭时保存备忘录失败")
            QMessageBox.warning(self, "备忘录尚未保存", f"{error}\n\n请先复制未保存的文字，或解决保存问题后再关闭。")
            event.ignore()
            return
        self.store.close()
        event.accept()
