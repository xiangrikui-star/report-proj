import re
import math

from ..utils.constants import CATEGORY_KEYWORDS, EXTRACTION_CATEGORIES


# ── Numerical normalization ────────────────────────────

def normalize_number(raw: str) -> tuple[float | None, str, str]:
    """Parse a Chinese-mixed number string into (float_value, normalized_str, unit).

    Examples:
        "1,234.5万kWh" → (1234.5, "1234.5", "万kWh")
        "1.2亿㎡" → (120000000.0, "120000000", "㎡")
        "5000" → (5000.0, "5000", "")
        "85000㎡" → (85000.0, "85000", "㎡")
    """
    raw = raw.strip().replace(" ", "")
    if not raw:
        return None, "", ""

    # Step 1: Extract compound units (magnitude + dimension)
    unit = ""
    compound_units = [
        "万kWh", "万kW·h", "万kwh", "万kW*h",
        "万m3", "万m³", "万立方米", "万Nm3", "万Nm³",
        "万t", "万吨",
        "万m2", "万平方米", "万㎡",
        "万千瓦", "万千瓦时", "万kW", "万kw",
        "万tce", "万元", "亿元",
    ]
    for cu in sorted(compound_units, key=len, reverse=True):
        if raw.endswith(cu):
            unit = cu
            num_part = raw[:-len(cu)]
            break
    else:
        # Step 2: Extract simple dimensional units
        simple_units = [
            "kWh", "kW·h", "kwh", "kW*h", "MWh", "mWh",
            "m3", "m³", "立方米", "Nm3", "Nm³",
            "m2", "m²", "㎡", "平方米",
            "kW", "kw", "KW", "kVA", "kva", "KVA",
            "tce", "kgce", "吨标煤", "吨标准煤",
            "t", "吨", "kg", "千克", "L", "升",
            "m", "米", "ha", "公顷",
            "%", "％", "元", "美元",
            "人", "年", "天", "小时", "h", "min", "s",
        ]
        for su in sorted(simple_units, key=len, reverse=True):
            if raw.endswith(su):
                unit = su
                num_part = raw[:-len(su)]
                break
        else:
            num_part = raw

    # Step 3: Remove commas
    num_part = num_part.replace(",", "").replace("，", "")

    # Step 4: Handle Chinese magnitude prefixes (亿/万/千)
    magnitude = 1.0
    prefix = ""
    if "亿" in num_part:
        magnitude = 100000000
        prefix = "亿"
    elif "万" in num_part:
        magnitude = 10000
        prefix = "万"
    elif "千" in num_part:
        magnitude = 1000
        prefix = "千"

    num_part_clean = num_part.replace(prefix, "")

    try:
        value = float(num_part_clean) * magnitude
    except ValueError:
        return None, raw, unit

    return value, num_part, unit


# ── Expanded text-line classification patterns ─────────

# Each entry: (regex_pattern, category, key_group, value_group, unit_group)
# key_group and value_group are 1-indexed regex group numbers
TEXT_LINE_PATTERNS: list[tuple[str, str, int, int, int | None]] = [
    # === project_basic_info ===
    (r"(项目名称|建设单位|项目单位|工程名称|申报单位|承担单位)\s*[：:]\s*(.+)",
     "project_basic_info", 1, 2, None),
    (r"(建设地点|项目地址|建设地址|工程地点|所在地址|地理位置)\s*[：:]\s*(.+)",
     "project_basic_info", 1, 2, None),
    (r"(统一社会信用代码|信用代码|组织机构代码)\s*[：:]?\s*([\dA-Za-z]+)",
     "project_basic_info", 1, 2, None),
    (r"(建设性质|项目性质)\s*[：:]\s*(新建|改扩建|改建|扩建|技术改造|迁建|扩建项目)",
     "project_basic_info", 1, 2, None),
    (r"(行业类型|行业类别|所属行业)\s*[：:]\s*(.+)",
     "project_basic_info", 1, 2, None),
    (r"(项目投资|总投资|投资总额|工程投资)\s*[：:]?\s*([\d,.]+)\s*(万元|亿元|元)?",
     "project_basic_info", 1, 2, 3),
    (r"(法人代表|法定代表人|联系人)\s*[：:]\s*(.+)",
     "project_basic_info", 1, 2, None),

    # === building_parameters ===
    (r"(总建筑面积|总用地面积|计容建筑面积|计容面积)\s*[：:]?\s*([\d,.]+)\s*(㎡|m2|平方米|万㎡|万m2)?",
     "building_parameters", 1, 2, 3),
    (r"(建筑|用地|占地|规划用地|净用地|总用地).{0,3}(面积)\s*[：:]?\s*([\d,.]+)\s*(㎡|m2|平方米|万㎡|万m2|ha)?",
     "building_parameters", 1, 2, 3),
    (r"(地上面积|地下面积|地上建筑面积|地下建筑面积)\s*[：:]?\s*([\d,.]+)\s*(㎡|m2|平方米)?",
     "building_parameters", 1, 2, 3),
    (r"(层数|地上层数|地下层数|楼层)\s*[：:]?\s*([\d]+)\s*(层|F)?",
     "building_parameters", 1, 2, 3),
    (r"(建筑高度|高度|檐口高度|总高度)\s*[：:]?\s*([\d,.]+)\s*(m|米)?",
     "building_parameters", 1, 2, 3),
    (r"(容积率|绿地率|建筑密度|绿化率)\s*[：:]?\s*([\d,.]+)\s*(%|％)?",
     "building_parameters", 1, 2, 3),
    (r"(体形系数|体型系数|窗墙比|窗墙面积比|传热系数|遮阳系数|节能率|热工性能)\s*[：:]?\s*([\d,.]+)",
     "building_parameters", 1, 2, None),
    (r"(结构形式|结构体系|基础形式)\s*[：:]\s*(.+)",
     "building_parameters", 1, 2, None),

    # === energy_consumption — electricity ===
    (r"(年用电量|年耗电量|年电力消耗|年电力消费|年耗电|全年用电量|总用电量|年用电)\s*[：:]?\s*([\d,.]+)\s*(万kWh|万kW·h|万kwh|万度|kWh|万kW\*h|MWh)?",
     "energy_consumption", 1, 2, 3),
    (r"(用电负荷|电力负荷|最大负荷|计算负荷|装机容量|用电容量)\s*[：:]?\s*([\d,.]+)\s*(kW|kw|KW|kVA|万千瓦|万kW)?",
     "energy_consumption", 1, 2, 3),
    (r"(有功功率|视在功率|无功功率)\s*[：:]?\s*([\d,.]+)\s*(kW|kVA|kvar)?",
     "energy_consumption", 1, 2, 3),

    # === energy_consumption — gas ===
    (r"(年用气量|天然气消耗|年天然气用量|天然气年用量|年耗气量|用气量|燃气用量|天然气用量)\s*[：:]?\s*([\d,.]+)\s*(万m3|万m³|万立方米|m3|m³|万Nm3|Nm3)?",
     "energy_consumption", 1, 2, 3),

    # === energy_consumption — diesel/oil ===
    (r"(柴油|年用柴油|柴油消耗|柴油用量|年用油量|汽油|燃料油)\s*[：:]?\s*([\d,.]+)\s*(t|吨|kg|L|升)?",
     "energy_consumption", 1, 2, 3),

    # === energy_consumption — water ===
    (r"(年用水量|耗水量|年耗水量|用水量|年用水|日用水量|最高日用水量|平均日用水量)\s*[：:]?\s*([\d,.]+)\s*(万t|万吨|万m3|万m³|t|吨|m3|m³|万立方米)?",
     "energy_consumption", 1, 2, 3),

    # === energy_consumption — comprehensive ===
    (r"(综合能耗|总能耗|年综合能耗|年总能耗|能源消费总量|综合能源消费量)\s*[：:]?\s*([\d,.]+)\s*(tce|吨标煤|吨标准煤|万tce)?",
     "energy_consumption", 1, 2, 3),
    (r"(单位面积能耗|单位建筑面积能耗|单位产值能耗|单位产品能耗|能耗指标|当量值|等价值)\s*[：:]?\s*([\d,.]+)\s*(tce/m2|tce/㎡|kgce/m2|tce/万元)?",
     "energy_consumption", 1, 2, 3),
    (r"(节能率|综合节能率|节能量)\s*[：:]?\s*([\d,.]+)\s*(%|％|tce)?",
     "energy_consumption", 1, 2, 3),

    # === energy_coefficients ===
    (r"(电力.{0,5}折标|电力.{0,5}系数)\s*[：:]?\s*([\d,.]+)\s*(tce/万kWh)?",
     "energy_coefficients", 1, 2, 3),
    (r"(天然气.{0,5}折标|天然气.{0,5}系数)\s*[：:]?\s*([\d,.]+)\s*(tce/万m3)?",
     "energy_coefficients", 1, 2, 3),
    (r"(柴油.{0,5}折标|柴油.{0,5}系数)\s*[：:]?\s*([\d,.]+)\s*(tce/t)?",
     "energy_coefficients", 1, 2, 3),
    (r"(碳排放因子|电网排放因子|电力排放因子)\s*[：:]?\s*([\d,.]+)\s*(t-CO2/万kWh|kgCO2/kWh)?",
     "energy_coefficients", 1, 2, 3),

    # === equipment_list ===
    (r"(变压器|变压器容量|变压器型号)\s*[：:]?\s*([\d,.]+\s*(kVA|kva|KVA|kW|kw)?.*)",
     "equipment_list", 1, 2, None),
    (r"(空调|冷水机组|冷却塔|热泵机组|多联机|分体空调)\s*[：:]?\s*([\d,.]+\s*(kW|RT|USRT|冷吨)?.*)",
     "equipment_list", 1, 2, None),
    (r"(电梯|客梯|货梯|消防梯|扶梯|自动扶梯)\s*[：:]?\s*(.+)",
     "equipment_list", 1, 2, None),
    (r"(风机|水泵|压缩机|空压机|锅炉|发电机组|电动机|电机)\s*[：:]?\s*([\d,.]+\s*(kW|kw|台)?.*)",
     "equipment_list", 1, 2, None),
    (r"(照明|照明功率|照明密度|LPD)\s*[：:]?\s*([\d,.]+)\s*(W/m2|W/㎡)?",
     "equipment_list", 1, 2, 3),
    (r"(额定功率|单机功率|装机功率|设备容量|运行功率|待机功率)\s*[：:]?\s*([\d,.]+)\s*(kW|kw|KW)?",
     "equipment_list", 1, 2, 3),

    # === energy_saving_measures ===
    (r"(节能措施|节能技术|节能设计|节能方案|节能对策)\s*[：:]\s*(.+)",
     "energy_saving_measures", 1, 2, None),
    (r"(绿色建筑|绿色建筑评价|绿色建筑等级|绿建等级|绿建星级)\s*[：:]?\s*(.+)",
     "energy_saving_measures", 1, 2, None),
    (r"(可再生能源|太阳能|光伏|地源热泵|空气源热泵|风能|生物质)\s*[：:]?\s*(.+)",
     "energy_saving_measures", 1, 2, None),

    # === review_opinions ===
    (r"(审查意见|审查结论|审查结果|评审意见|评审结论|评估意见)\s*[：:]\s*(.+)",
     "review_opinions", 1, 2, None),

    # === management_regulations ===
    (r"(管理制度|管理规定|管理办法|能源管理制度|节能管理制度)\s*[：:]\s*(.+)",
     "management_regulations", 1, 2, None),
]


class DataClassifier:
    def classify_key(self, key: str) -> str:
        for category, keywords in CATEGORY_KEYWORDS.items():
            for kw in keywords:
                if kw in key:
                    return category
        return "other"

    def classify_table_row(self, row: list[str]) -> tuple[str, str, str]:
        if len(row) < 2:
            return ("other", "", "")

        for i, cell in enumerate(row):
            cell_str = str(cell).strip()
            for category, keywords in CATEGORY_KEYWORDS.items():
                for kw in keywords:
                    if kw in cell_str:
                        value = ""
                        for j in range(i + 1, len(row)):
                            if str(row[j]).strip():
                                value = str(row[j]).strip()
                                break
                        return (category, cell_str, value)

        return ("other", "", "")

    def classify_text_lines(self, text: str) -> list[dict]:
        """Run all patterns against text and return classified extraction items."""
        results = []
        seen_keys: set[str] = set()

        for pattern, category, key_group, val_group, unit_group in TEXT_LINE_PATTERNS:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                key = m.group(key_group).strip() if m.group(key_group) else ""
                value = m.group(val_group).strip() if m.group(val_group) else ""

                # Append unit if captured
                unit = ""
                if unit_group is not None and m.lastindex and m.lastindex >= unit_group:
                    unit = (m.group(unit_group) or "").strip()
                if unit:
                    value = f"{value}{unit}"

                if not key or not value:
                    continue

                # Dedup by key
                dedup = f"{category}:{key}"
                if dedup in seen_keys:
                    continue
                seen_keys.add(dedup)

                # Try numerical normalization
                num_val, _, detected_unit = normalize_number(value)

                results.append({
                    "category": category,
                    "key": key,
                    "value": value,
                    "source": m.group(0)[:500],
                    "confidence": 0.75,
                    "numeric_value": num_val,
                    "unit": detected_unit or unit,
                })

        return results
