from __future__ import annotations

import argparse
import json
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import APP_NAME
from .legacy import read_legacy
from .storage import Store


def app_root() -> Path:
    return (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent.parent
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--data-dir", type=Path, help="独立的数据目录；默认是程序旁的 data 文件夹")
    parser.add_argument("--import-legacy", type=Path, help="导入指定旧文本（同一份文件不会重复导入）")
    parser.add_argument("--check", action="store_true", help="检查并打印统计，然后退出，不打开界面")
    parser.add_argument("--report-file", type=Path, help="将 --check 的统计同时保存为 JSON 文件")
    args = parser.parse_args(argv)
    data_dir = (args.data_dir or app_root() / "data").resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir = data_dir / "logs"
    log_dir.mkdir(exist_ok=True)
    handler = RotatingFileHandler(log_dir / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler])

    from PySide6.QtCore import QLockFile

    lock = QLockFile(str(data_dir / "clues.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if args.check:
            print("该账本已在另一个窗口打开。", file=sys.stderr)
        else:
            from PySide6.QtWidgets import QApplication, QMessageBox

            app = QApplication(sys.argv[:1])
            QMessageBox.information(None, f"{APP_NAME} 已打开", "同一个账本已有窗口打开，请切换到已有窗口。")
        return 1
    try:
        store = Store(data_dir / "clues.sqlite3")
        if args.import_legacy:
            store.import_legacy(read_legacy(args.import_legacy), args.import_legacy.name)
        if args.check:
            friends = store.list_friends()
            result = {
                "friends": len(friends),
                "active": sum(not f.is_inactive(store.threshold) for f in friends if not f.archived),
                "inactive": sum(f.is_inactive(store.threshold) for f in friends if not f.archived),
                "received": sum(f.received for f in friends),
                "sent": sum(f.sent for f in friends),
                "balance": sum(f.balance for f in friends),
                "memo_characters": len(store.setting("memo")),
                "database": str(store.path),
            }
            report = json.dumps(result, ensure_ascii=True, indent=2)
            if args.report_file:
                args.report_file.write_text(report, encoding="utf-8")
            if sys.stdout is not None:
                print(report)
            store.close()
            return 0
        from PySide6.QtWidgets import QApplication, QMessageBox

        from .style import app_icon, apply_theme
        from .window import MainWindow

        app = QApplication(sys.argv[:1])
        app.setApplicationName(APP_NAME)
        app.setOrganizationName("edremy")
        apply_theme(app)
        app.setWindowIcon(app_icon())

        def exception_hook(kind, error, tb):
            logging.error("未处理的异常", exc_info=(kind, error, tb))
            QMessageBox.critical(None, "操作未完成", f"{error}\n\n详细日志：{log_dir / 'app.log'}")

        sys.excepthook = exception_hook
        window = MainWindow(store)
        available = app.primaryScreen().availableGeometry()
        window.resize(min(1160, available.width() - 40), min(850, available.height() - 60))
        window.show()
        return app.exec()
    except Exception as error:
        logging.exception("启动失败")
        if args.check:
            print(f"启动失败：{error}", file=sys.stderr)
        else:
            from PySide6.QtWidgets import QApplication, QMessageBox

            app = QApplication.instance() or QApplication(sys.argv[:1])
            QMessageBox.critical(None, f"无法启动 {APP_NAME}", f"{error}\n\n日志：{log_dir / 'app.log'}")
        return 1
    finally:
        lock.unlock()
