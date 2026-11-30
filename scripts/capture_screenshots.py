"""Render README screenshots using an isolated, entirely fictional ledger."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main():
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication

    from clue_recorder.dialogs import FriendDialog
    from clue_recorder.domain import now
    from clue_recorder.storage import Store
    from clue_recorder.style import apply_theme
    from clue_recorder.window import MainWindow

    app = QApplication.instance() or QApplication([])
    # The offscreen Windows backend does not enumerate the system font directory.
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for filename in ["msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "segoeuib.ttf"]:
        if (fonts / filename).exists():
            QFontDatabase.addApplicationFont(str(fonts / filename))
    apply_theme(app)
    output = ROOT / "docs" / "images"
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="clue-screenshots-") as temporary:
        temporary = Path(temporary).resolve()
        assert temporary.is_relative_to(Path(tempfile.gettempdir()).resolve())
        store = Store(temporary / "clues.sqlite3", auto_backup=False)
        aliases = [
            "晨星",
            "远航",
            "蓝湾",
            "晴空",
            "松风",
            "拾光",
            "青岚",
            "小满",
            "初夏",
            "云间",
            "晚晴",
            "深冬",
            "月白",
            "归帆",
        ]
        first = None
        for index, alias in enumerate(aliases):
            friend_id = store.save_friend(
                f"示例·{alias}",
                uid=f"DEMO-{index + 1:03}",
                note="虚构的演示好友，用于展示界面与记账功能。",
                opening_received=max(5, 42 - index * 3),
                opening_sent=18 + index % 7,
                manual_inactive=index >= 10,
            )
            first = first or friend_id
            store.add_entry(friend_id, "receive", 2, occurred_at=now() - timedelta(days=index % 8))
        store.add_entry(first, "send", 1, note="回赠示例：已在游戏中送出。")
        store.add_entry(first, "pair", 2, note="互送两轮，双方各两条。")
        revoked = store.add_entry(first, "receive", 1, note="重复录入的示例，已撤销。")
        store.void_entry(revoked)
        store.set_setting(
            "memo",
            "演示备忘录\n\n回赠计划\n· 优先查看差值为正的活跃好友。\n· 给好友送出线索后，及时点击“送出 ＋1”。\n\n日常检查\n· 用搜索框查找昵称、UID 或备注。\n· 定期创建完整备份，迁移时保留 data 文件夹。\n\n以上好友与记录均为虚构，仅用于文档截图。",
        )
        window = MainWindow(store)
        window.resize(1160, 850)
        window.show()
        window.select_friend(first)
        app.processEvents()
        window.grab().save(str(output / "ledger.png"))
        measurement = {
            "viewport_height": window.table.viewport().height(),
            "row_height": window.table.rowHeight(1),
            "visible_rows": window.table.viewport().height() // window.table.rowHeight(1),
        }
        detail = FriendDialog(store, store.friend(first), window)
        detail.show()
        app.processEvents()
        detail.grab().save(str(output / "friend-details.png"))
        detail.close()
        window.tabs.setCurrentWidget(window.recent_tab)
        app.processEvents()
        window.grab().save(str(output / "recent-entries.png"))
        window.tabs.setCurrentWidget(window.memo_tab)
        app.processEvents()
        window.grab().save(str(output / "memo.png"))
        window.close()
    print(json.dumps(measurement, ensure_ascii=True))


if __name__ == "__main__":
    main()
