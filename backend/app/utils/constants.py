# 折标煤系数 (tce per unit) — GB/T 2589-2008
DEFAULT_ENERGY_COEFFICIENTS = {
    "electricity": {"value": 1.229, "unit": "tce/万kWh", "name": "电力"},
    "natural_gas": {"value": 13.3, "unit": "tce/万m³", "name": "天然气"},
    "diesel": {"value": 1.4571, "unit": "tce/t", "name": "柴油"},
    "water": {"value": 2.571, "unit": "tce/万t", "name": "耗水"},
}

# 碳排放因子 (t-CO2 per unit) — 广东省2021年电网
CARBON_EMISSION_FACTORS = {
    "electricity": {"value": 6.379, "unit": "t-CO2/万kWh", "name": "电力间接排放"},
    "natural_gas": {"value": 21.867219, "unit": "t-CO2/万m³", "name": "天然气直接排放"},
    "diesel": {"value": 3.2094531, "unit": "t-CO2/t", "name": "柴油直接排放"},
}

# 数据分类类别
EXTRACTION_CATEGORIES = [
    "project_basic_info",        # 项目基本信息
    "building_parameters",       # 建筑参数
    "energy_consumption",        # 能源消耗数据
    "energy_coefficients",       # 折标系数
    "equipment_list",            # 设备清单
    "energy_saving_measures",    # 节能措施
    "review_opinions",           # 审查意见
    "management_regulations",    # 管理制度
    "contracts",                 # 合同文件
    "other",                     # 其他
]

# 分类关键词映射
CATEGORY_KEYWORDS = {
    "project_basic_info": [
        "项目名称", "建设单位", "建设地点", "项目单位", "统一社会信用代码",
        "建设性质", "行业类型", "项目投资", "法人代表", "工程名称",
        "申报单位", "承担单位", "建设地址", "项目地址", "信用代码",
        "组织机构代码", "所属行业", "行业类别", "总投资", "法定代表人",
        "联系人", "联系方式", "联系电话",
    ],
    "building_parameters": [
        "建筑面积", "用地面积", "占地面积", "地上面积", "地下面积",
        "层数", "高度", "建筑类型", "容积率", "绿地率", "建筑密度",
        "体形系数", "窗墙比", "传热系数", "遮阳系数", "计容面积",
        "总建筑面积", "总用地面积", "地上建筑面积", "地下建筑面积",
        "建筑高度", "结构形式", "结构体系", "基础形式", "绿化率",
        "檐口高度", "建筑层数", "楼层", "热工性能",
    ],
    "energy_consumption": [
        "年用电量", "年耗电量", "电力消耗", "用电负荷", "年电力消费",
        "天然气", "用气量", "柴油", "耗水量", "用水量", "年用气量",
        "综合能耗", "单位能耗", "节能率", "年用水量", "年耗水量",
        "总用电量", "装机容量", "计算负荷", "最大负荷", "电力负荷",
        "天然气消耗", "天然气用量", "年用柴油", "柴油消耗", "柴油用量",
        "日用水量", "最高日用水量", "综合能源消费量", "单位面积能耗",
        "当量值", "等价值", "节能量", "总能耗",
    ],
    "energy_coefficients": [
        "折标系数", "当量值", "等价值", "tce", "碳排放因子",
        "电力排放因子", "电网排放因子", "折标煤系数",
    ],
    "equipment_list": [
        "设备名称", "额定功率", "数量", "设备清单", "主要设备",
        "变压器", "空调", "电梯", "风机", "水泵", "照明",
        "冷水机组", "冷却塔", "热泵机组", "多联机", "分体空调",
        "压缩机", "空压机", "锅炉", "发电机组", "电动机",
        "装机功率", "设备容量", "运行功率", "照明功率", "照明密度",
        "单机功率", "客梯", "货梯", "消防梯",
    ],
    "energy_saving_measures": [
        "节能措施", "节能技术", "节能设计", "节能方案",
        "绿色建筑", "可再生能源", "余热回收", "变频",
        "太阳能", "光伏", "地源热泵", "空气源热泵",
        "节能对策", "绿建等级", "绿建星级", "绿色建筑评价",
    ],
    "review_opinions": [
        "审查意见", "审查结论", "复审", "审查日期", "审查单位",
        "评审意见", "评审结论", "评估意见",
    ],
    "management_regulations": [
        "管理制度", "管理规定", "管理办法", "能源管理",
        "检查管理", "计量管理", "备案", "能源管理制度",
        "节能管理制度", "节能管理",
    ],
    "contracts": [
        "合同", "协议", "供用气", "供电", "签订日期",
        "供电协议", "供气协议", "供用气合同",
    ],
}

# 报告章节
REPORT_SECTIONS = [
    "项目概况",
    "分析评价依据",
    "项目建设及运营方案节能降碳分析和比选",
    "项目能源消费情况",
]

# ── 公式白名单（只有白名单内的公式才能被执行）──
# 格式: { "id": 唯一标识, "name": 公式名称, "formula": 公式表达式, "parameters": [...], "source": 出处 }
FORMULA_WHITELIST = {
    "tce_electricity": {
        "id": "tce_electricity",
        "name": "电力折标煤",
        "formula": "E_tce = E_kWh × 1.229 / 10000",
        "parameters": ["electricity_kwh"],
        "unit": "tce",
        "source": "GB/T 2589-2008",
        "description": "将电力消耗（万kWh）折算为标准煤（tce）",
    },
    "tce_natural_gas": {
        "id": "tce_natural_gas",
        "name": "天然气折标煤",
        "formula": "G_tce = G_m3 × 13.3 / 10000",
        "parameters": ["natural_gas_m3"],
        "unit": "tce",
        "source": "GB/T 2589-2008",
        "description": "将天然气消耗（万m³）折算为标准煤（tce）",
    },
    "tce_diesel": {
        "id": "tce_diesel",
        "name": "柴油折标煤",
        "formula": "D_tce = D_t × 1.4571",
        "parameters": ["diesel_t"],
        "unit": "tce",
        "source": "GB/T 2589-2008",
        "description": "将柴油消耗（t）折算为标准煤（tce）",
    },
    "tce_water": {
        "id": "tce_water",
        "name": "耗水折标煤",
        "formula": "W_tce = W_t × 2.571 / 10000",
        "parameters": ["water_t"],
        "unit": "tce",
        "source": "GB/T 2589-2008",
        "description": "将耗水量（t）折算为标准煤（tce，等价值）",
    },
    "total_tce": {
        "id": "total_tce",
        "name": "综合能耗（当量值）",
        "formula": "Total_tce = E_tce + G_tce + D_tce + W_tce",
        "parameters": ["electricity_tce", "natural_gas_tce", "diesel_tce", "water_tce"],
        "unit": "tce",
        "source": "GB/T 2589-2008",
        "description": "项目综合能耗总量（当量值）",
    },
    "carbon_electricity": {
        "id": "carbon_electricity",
        "name": "电力间接碳排放",
        "formula": "C_elec = E_kWh × 6.379",
        "parameters": ["electricity_kwh"],
        "unit": "t-CO₂",
        "source": "广东省2021年电网碳排放因子",
        "description": "电力消耗产生的间接CO₂排放",
    },
    "carbon_natural_gas": {
        "id": "carbon_natural_gas",
        "name": "天然气直接碳排放",
        "formula": "C_gas = G_m3 × 21.867219",
        "parameters": ["natural_gas_m3"],
        "unit": "t-CO₂",
        "source": "天然气碳排放因子",
        "description": "天然气燃烧产生的直接CO₂排放",
    },
    "carbon_diesel": {
        "id": "carbon_diesel",
        "name": "柴油直接碳排放",
        "formula": "C_diesel = D_t × 3.2094531",
        "parameters": ["diesel_t"],
        "unit": "t-CO₂",
        "source": "柴油碳排放因子",
        "description": "柴油燃烧产生的直接CO₂排放",
    },
    "total_carbon": {
        "id": "total_carbon",
        "name": "碳排放总量",
        "formula": "Total_C = C_elec + C_gas + C_diesel",
        "parameters": ["electricity_carbon", "natural_gas_carbon", "diesel_carbon"],
        "unit": "t-CO₂",
        "source": "碳排放因子法",
        "description": "项目碳排放总量",
    },
    "unit_area_energy": {
        "id": "unit_area_energy",
        "name": "单位建筑面积综合能耗",
        "formula": "U_energy = Total_tce / building_area",
        "parameters": ["total_tce", "building_area"],
        "unit": "tce/m²",
        "source": "GB/T 2589-2008",
        "description": "单位建筑面积的综合能耗指标",
    },
    "equipment_annual_power": {
        "id": "equipment_annual_power",
        "name": "设备年用电量",
        "formula": "E_annual = P_kW × Q × H × LF / 10000",
        "parameters": ["power_kw", "quantity", "hours", "load_factor"],
        "unit": "万kWh",
        "source": "通用电气工程计算公式",
        "description": "设备年用电量估算（转为万kWh）",
    },
}

# 报告章节对应的模板变量
SECTION_VARIABLES = {
    "项目概况": [
        "project.name", "project.owner", "project.owner_code",
        "project.location", "project.project_type", "project.industry_type",
        "project.building_area", "project.site_area",
    ],
    "分析评价依据": [
        "laws", "regulations", "standards", "supporting_files",
    ],
    "项目建设及运营方案节能降碳分析和比选": [
        "construction_plan", "energy_saving_measures", "equipment_list",
        "auxiliary_facilities",
    ],
    "项目能源消费情况": [
        "electricity_consumption", "natural_gas_consumption",
        "diesel_consumption", "water_consumption", "total_tce",
        "carbon_emission_total",
    ],
}
