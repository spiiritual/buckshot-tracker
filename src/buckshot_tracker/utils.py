from __future__ import annotations

from enum import Enum
from typing import Any


class Item(Enum):
    HANDSAW = "handsaw"
    MAGNIFYING_GLASS = "magnifying glass"
    JAMMER = "jammer"
    CIGARETTES = "cigarettes"
    BEER = "beer"
    BURNER_PHONE = "burner phone"
    EXPIRED_MEDICINE = "expired medicine"
    ADRENALINE = "adrenaline"
    INVERTER = "inverter"
    INDICATOR_REMOTE = "indicator remote"

    @property
    def label(self) -> str:
        return self.value

    @classmethod
    def from_id(cls, item_id: int) -> Item | None:
        ids = {
            1: cls.HANDSAW,
            2: cls.MAGNIFYING_GLASS,
            3: cls.JAMMER,
            4: cls.CIGARETTES,
            5: cls.BEER,
            6: cls.BURNER_PHONE,
            7: cls.EXPIRED_MEDICINE,
            8: cls.ADRENALINE,
            9: cls.INVERTER,
            10: cls.INDICATOR_REMOTE,
        }
        return ids.get(item_id)

    @classmethod
    def from_label(cls, label: str) -> Item | None:
        canonical_label = canonicalize_item_label(label)
        for item in cls:
            if canonicalize_item_label(item.label) == canonical_label:
                return item
        return None


def canonicalize_item_label(value: str) -> str:
    return " ".join(str(value).strip().lower().replace("-", " ").replace("_", " ").split())


def normalize_shell(value: Any) -> str:
    text = str(value).strip().lower()
    if text in {"live", "blank"}:
        return text
    return ""


def flip_shell(shell: str) -> str:
    if shell == "live":
        return "blank"
    if shell == "blank":
        return "live"
    return ""


def safe_int(value: Any, fallback: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return fallback


def item_name_for_id(item_id: int) -> str:
    item = Item.from_id(item_id)
    return item.label if item is not None else f"item {item_id}"
