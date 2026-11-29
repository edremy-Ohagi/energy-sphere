from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

CHINA_TZ = timezone(timedelta(hours=8), "Asia/Shanghai")


def now() -> datetime:
    return datetime.now(CHINA_TZ)


def timestamp(value: datetime | str | None = None) -> str:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    value = value or now()
    if value.tzinfo is None:
        value = value.replace(tzinfo=CHINA_TZ)
    return value.astimezone(CHINA_TZ).isoformat(timespec="seconds")


@dataclass(frozen=True)
class Friend:
    id: int
    name: str
    uid: str
    note: str
    opening_received: int
    opening_sent: int
    received: int
    sent: int
    created_at: str
    observed_since: str
    legacy_inactive: bool
    manual_inactive: bool
    relationship_lost: bool
    archived: bool
    last_exchange: str | None
    source_line: str

    @property
    def balance(self) -> int:
        return self.received - self.sent

    def inactivity_reason(self, threshold: int = 30, on: date | None = None) -> str:
        if self.relationship_lost:
            return "好友关系已丢失"
        if self.manual_inactive:
            return "手动设为不活跃"
        if self.legacy_inactive and not self.last_exchange:
            return "原记录不活跃"
        anchor = datetime.fromisoformat(self.last_exchange or self.observed_since).date()
        days = ((on or now().date()) - anchor).days
        if days > threshold:
            return f"超过 {threshold} 天无往来"
        return ""

    def is_inactive(self, threshold: int = 30, on: date | None = None) -> bool:
        return bool(self.inactivity_reason(threshold, on))


@dataclass(frozen=True)
class LegacyFriend:
    name: str
    received: int
    sent: int
    inactive: bool
    line_number: int
    original: str


@dataclass(frozen=True)
class LegacyData:
    friends: tuple[LegacyFriend, ...]
    notes: str
    digest: str
    original_text: str
    warnings: tuple[str, ...]
