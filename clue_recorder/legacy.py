from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .domain import LegacyData, LegacyFriend


def parse_legacy(text: str) -> LegacyData:
    """Parse the user's two-list format; unrelated text is preserved as notes."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    friends: list[LegacyFriend] = []
    notes: list[str] = []
    warnings: list[str] = []
    section = 0
    names: set[str] = set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if re.fullmatch(r"={3,}", line):
            section += 1
            continue
        if not line:
            continue
        match = re.fullmatch(r"([@#]*)(.*?)(1+)", line) if section < 2 else None
        if not match or not match[2].strip():
            notes.append(raw)
            if section < 2 and line.startswith(("@", "#")):
                warnings.append(f"第 {number} 行未识别为好友，已保留为备注：{line}")
            continue
        marks, name, ones = match.groups()
        if "@" in marks and "#" in marks:
            warnings.append(f"第 {number} 行同时包含 @ 和 #，请核对差额。")
        name = name.strip()
        if name in names:
            raise ValueError(f"第 {number} 行好友名重复：{name}。请先区分同名好友。")
        names.add(name)
        balance = marks.count("@") - marks.count("#")
        pairs = len(ones)
        friends.append(
            LegacyFriend(
                name,
                pairs + max(balance, 0),
                pairs + max(-balance, 0),
                section == 0,
                number,
                raw,
            )
        )
    if not friends:
        raise ValueError("没有识别到好友记录。请使用“前缀 @/#＋好友名＋尾部连续 1”的格式。")
    return LegacyData(
        tuple(friends),
        "\n".join(notes),
        hashlib.sha256(text.encode("utf-8")).hexdigest(),
        text,
        tuple(warnings),
    )


def read_legacy(path: Path) -> LegacyData:
    content = path.read_bytes()
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("gb18030")
    return parse_legacy(text)
