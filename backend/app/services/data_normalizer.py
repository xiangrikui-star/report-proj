"""Post-processing normalization for extracted data.
Handles numerical normalization, unit standardization, deduplication, and sanity checks.
"""

import re
import math
from dataclasses import dataclass, field

from ..models.extraction import ExtractedData


# ── Unit standardization map ───────────────────────────

UNIT_STANDARD_MAP = {
    # Area
    "㎡": "㎡", "m2": "㎡", "m²": "㎡", "平方米": "㎡", "sqm": "㎡",
    "万㎡": "万㎡", "万m2": "万㎡", "万平方米": "万㎡",
    "ha": "ha", "公顷": "ha",
    # Energy — electricity
    "万kWh": "万kWh", "万kW·h": "万kWh", "万kwh": "万kWh",
    "万度": "万kWh", "万kW*h": "万kWh",
    "kWh": "kWh", "kW·h": "kWh", "度": "kWh",
    "MWh": "MWh",
    # Energy — gas
    "万m3": "万m³", "万m³": "万m³", "万立方米": "万m³",
    "万Nm3": "万Nm³", "Nm3": "Nm³",
    "m3": "m³", "m³": "m³", "立方米": "m³",
    # Energy — oil
    "t": "t", "吨": "t", "万t": "万t", "万吨": "万t",
    "kg": "kg", "千克": "kg", "L": "L", "升": "L",
    # Energy — comprehensive
    "tce": "tce", "吨标煤": "tce", "吨标准煤": "tce",
    "万tce": "万tce",
    "kgce": "kgce",
    # Power
    "kW": "kW", "kw": "kW", "KW": "kW",
    "万kW": "万kW", "万千瓦": "万kW",
    "kVA": "kVA", "kva": "kVA", "KVA": "kVA",
    # Water
    "万t": "万t", "万吨": "万t",
    # Other
    "%": "%", "％": "%",
    "m": "m", "米": "m",
    "万元": "万元", "亿元": "亿元", "元": "元",
}


def standardize_unit(unit: str) -> str:
    """Map variant unit strings to a canonical form."""
    if not unit:
        return ""
    return UNIT_STANDARD_MAP.get(unit, unit)


# ── Number parsing with Chinese magnitude ──────────────

def parse_chinese_number(raw: str) -> tuple[float | None, str]:
    """Parse a number string that may contain Chinese magnitude prefixes.

    Returns (numeric_value, normalized_string).
    """
    if not raw:
        return None, raw

    s = raw.strip().replace(" ", "").replace(",", "").replace("，", "")

    magnitude = 1.0
    for prefix, mult in [("亿", 1e8), ("万", 1e4), ("千", 1e3)]:
        if prefix in s:
            magnitude = mult
            s = s.replace(prefix, "")
            break

    try:
        return float(s) * magnitude, s
    except ValueError:
        return None, raw


# ── Sanity ranges per category ─────────────────────────
# (min, max, unit) — values outside this range are flagged

SANITY_RANGES: dict[str, dict[str, tuple[float, float]]] = {
    "building_parameters": {
        "建筑面积": (100, 1000000),       # 100㎡ ~ 100万㎡
        "用地面积": (100, 2000000),
        "建筑高度": (3, 600),              # meters
        "容积率": (0.1, 20.0),
        "绿地率": (1.0, 80.0),            # %
        "建筑密度": (1.0, 80.0),
        "体形系数": (0.05, 0.8),
        "窗墙比": (0.1, 1.0),
        "层数": (1, 200),
    },
    "energy_consumption": {
        "年用电量": (1, 100000),           # 1 ~ 10万 万kWh
        "年用气量": (0.1, 10000),          # 万m³
        "年用水量": (0.1, 10000),          # 万t
        "柴油": (0.1, 10000),              # t
        "综合能耗": (1, 100000),           # tce
        "单位面积能耗": (0.1, 500),        # kgce/m² or tce/万㎡
    },
    "equipment_list": {
        "额定功率": (0.1, 10000),          # kW
        "装机容量": (1, 100000),           # kW
    },
}


@dataclass
class NormalizationResult:
    original: ExtractedData
    normalized_value: float | None = None
    normalized_unit: str = ""
    is_duplicate: bool = False
    duplicate_of_id: int | None = None
    is_suspicious: bool = False
    suspicion_reason: str = ""
    suggested_value: str = ""


class DataNormalizer:
    """Post-process extracted data: normalize, deduplicate, validate."""

    def normalize_value(self, value_str: str) -> tuple[str, float | None, str]:
        """Normalize a value string.

        Returns (display_value, numeric_value, normalized_unit).
        """
        if not value_str:
            return "", None, ""

        # Delegate to the robust normalize_number which handles Chinese magnitudes
        from .data_classifier import normalize_number
        num_val, _, raw_unit = normalize_number(value_str)
        norm_unit = standardize_unit(raw_unit)

        if num_val is not None:
            display = f"{num_val} {norm_unit}".strip()
            return display, num_val, norm_unit

        return value_str, None, norm_unit

    def check_sanity(self, key: str, value: float | None, category: str) -> tuple[bool, str]:
        """Check if a value falls within reasonable bounds for its category and key.

        Returns (is_suspicious, reason).
        """
        if value is None:
            return False, ""

        ranges = SANITY_RANGES.get(category, {})
        # Try fuzzy key matching
        for range_key, (lo, hi) in ranges.items():
            if range_key in key or key in range_key:
                if value < lo or value > hi:
                    return True, f"数值 {value} 超出合理范围 [{lo}, {hi}]，请核实"
                return False, ""

        return False, ""

    def deduplicate(
        self, items: list[ExtractedData]
    ) -> list[ExtractedData]:
        """Merge duplicate extraction results, keeping the highest confidence entry."""
        groups: dict[str, list[ExtractedData]] = {}

        for item in items:
            # Group key: category + data_key normalization
            group_key = f"{item.category}|{item.data_key.strip()}"
            if group_key not in groups:
                groups[group_key] = []
            groups[group_key].append(item)

        result = []
        for items_list in groups.values():
            if len(items_list) == 1:
                result.append(items_list[0])
            else:
                # Keep highest confidence, mark others
                best = max(items_list, key=lambda x: (x.confidence or 0, x.is_ai_generated))
                result.append(best)

        return result

    def process(
        self, items: list[ExtractedData], *, dedup: bool = True, validate: bool = True
    ) -> tuple[list[ExtractedData], list[str]]:
        """Full normalization pipeline.

        Returns (normalized_items, warnings).
        """
        warnings: list[str] = []
        processed: list[ExtractedData] = []

        for item in items:
            # Normalize numeric values in data_value
            norm_display, num_val, norm_unit = self.normalize_value(item.data_value)
            if norm_display and norm_display != item.data_value:
                item.data_value = norm_display
            if norm_unit and norm_unit != item.data_unit:
                item.data_unit = norm_unit

            # Sanity check
            if validate and num_val is not None:
                is_sus, reason = self.check_sanity(
                    item.data_key, num_val, item.category
                )
                if is_sus:
                    item.confidence = min(item.confidence or 0.5, 0.45)
                    warnings.append(f"[可疑数据] {item.category}/{item.data_key}: {reason}")

            processed.append(item)

        # Deduplicate
        if dedup:
            before = len(processed)
            processed = self.deduplicate(processed)
            if len(processed) < before:
                warnings.append(f"[去重] 从 {before} 条中合并重复，保留 {len(processed)} 条")

        return processed, warnings
