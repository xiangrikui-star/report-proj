from dataclasses import dataclass, field

from ..utils.constants import DEFAULT_ENERGY_COEFFICIENTS, CARBON_EMISSION_FACTORS, FORMULA_WHITELIST


@dataclass
class EnergySummary:
    electricity_kwh: float = 0.0
    natural_gas_m3: float = 0.0
    diesel_t: float = 0.0
    water_t: float = 0.0
    electricity_tce: float = 0.0
    natural_gas_tce: float = 0.0
    diesel_tce: float = 0.0
    water_tce: float = 0.0
    total_tce: float = 0.0
    electricity_carbon: float = 0.0
    natural_gas_carbon: float = 0.0
    diesel_carbon: float = 0.0
    total_carbon: float = 0.0
    unit_product_energy: float = 0.0
    unit_area_energy: float = 0.0


@dataclass
class EquipmentEnergy:
    name: str = ""
    annual_power_kwh: float = 0.0
    tce: float = 0.0
    carbon: float = 0.0


class CalculationEngine:
    def __init__(self, coefficients: dict = None, carbon_factors: dict = None):
        self.coefficients = coefficients or DEFAULT_ENERGY_COEFFICIENTS
        self.carbon_factors = carbon_factors or CARBON_EMISSION_FACTORS

    def tce(self, energy_type: str, amount: float) -> float:
        if energy_type in self.coefficients:
            return amount * self.coefficients[energy_type]["value"]
        return 0.0

    def carbon(self, energy_type: str, amount: float) -> float:
        if energy_type in self.carbon_factors:
            return amount * self.carbon_factors[energy_type]["value"]
        return 0.0

    def calculate_equipment(
        self,
        name: str,
        power_kw: float,
        quantity: int,
        annual_hours: int = 8400,
        load_factor: float = 0.8,
    ) -> EquipmentEnergy:
        annual_power = power_kw * quantity * annual_hours * load_factor / 10000
        return EquipmentEnergy(
            name=name,
            annual_power_kwh=annual_power,
            tce=self.tce("electricity", annual_power),
            carbon=self.carbon("electricity", annual_power),
        )

    def calculate_total(self, extracted_data: dict[str, str]) -> EnergySummary:
        summary = EnergySummary()

        def get_val(*keys):
            for k in keys:
                if k in extracted_data:
                    try:
                        return float(str(extracted_data[k]).replace(",", ""))
                    except (ValueError, TypeError):
                        pass
            return 0.0

        summary.electricity_kwh = get_val(
            "年用电量", "年耗电量", "电力消耗", "electricity"
        )
        summary.natural_gas_m3 = get_val("天然气消耗", "年用气量", "natural_gas")
        summary.diesel_t = get_val("柴油消耗", "diesel")
        summary.water_t = get_val("年用水量", "耗水量", "water")

        summary.electricity_tce = self.tce("electricity", summary.electricity_kwh)
        summary.natural_gas_tce = self.tce("natural_gas", summary.natural_gas_m3)
        summary.diesel_tce = self.tce("diesel", summary.diesel_t)
        summary.water_tce = self.tce("water", summary.water_t / 10000)

        summary.total_tce = (
            summary.electricity_tce
            + summary.natural_gas_tce
            + summary.diesel_tce
            + summary.water_tce
        )

        summary.electricity_carbon = self.carbon("electricity", summary.electricity_kwh)
        summary.natural_gas_carbon = self.carbon(
            "natural_gas", summary.natural_gas_m3
        )
        summary.diesel_carbon = self.carbon("diesel", summary.diesel_t)
        summary.total_carbon = (
            summary.electricity_carbon
            + summary.natural_gas_carbon
            + summary.diesel_carbon
        )

        building_area = get_val("建筑面积", "总建筑面积")
        if building_area > 0:
            summary.unit_area_energy = summary.total_tce / building_area

        return summary

    # ── 公式白名单验证 ──

    def get_whitelist(self) -> dict:
        """返回公式白名单"""
        return FORMULA_WHITELIST

    def validate_formula(self, formula_id: str) -> dict:
        """
        验证公式ID是否在白名单中。
        返回 {"valid": True/False, "formula": {...}, "error": "..."}
        """
        if formula_id not in FORMULA_WHITELIST:
            return {
                "valid": False,
                "formula_id": formula_id,
                "error": f"公式 '{formula_id}' 不在白名单中。可用公式: {list(FORMULA_WHITELIST.keys())}",
            }
        return {"valid": True, "formula": FORMULA_WHITELIST[formula_id]}

    def calculate_by_id(self, formula_id: str, params: dict[str, float]) -> dict:
        """
        按白名单公式ID执行计算。不在白名单的公式拒绝执行。
        返回 {"success": True/False, "result": float, "formula": {...}, "audit": {...}}
        """
        validation = self.validate_formula(formula_id)
        if not validation["valid"]:
            return {"success": False, "error": validation["error"]}

        formula = validation["formula"]
        required_params = formula["parameters"]
        missing = [p for p in required_params if p not in params]

        if missing:
            return {
                "success": False,
                "error": f"公式 '{formula_id}' 缺少参数: {missing}",
                "formula": formula,
            }

        # 执行公式计算
        p = params
        calculations = {
            "tce_electricity": lambda: p["electricity_kwh"] * 1.229 / 10000,
            "tce_natural_gas": lambda: p["natural_gas_m3"] * 13.3 / 10000,
            "tce_diesel": lambda: p["diesel_t"] * 1.4571,
            "tce_water": lambda: p["water_t"] * 2.571 / 10000,
            "total_tce": lambda: (p.get("electricity_tce", 0) + p.get("natural_gas_tce", 0) +
                                  p.get("diesel_tce", 0) + p.get("water_tce", 0)),
            "carbon_electricity": lambda: p["electricity_kwh"] * 6.379,
            "carbon_natural_gas": lambda: p["natural_gas_m3"] * 21.867219,
            "carbon_diesel": lambda: p["diesel_t"] * 3.2094531,
            "total_carbon": lambda: (p.get("electricity_carbon", 0) +
                                     p.get("natural_gas_carbon", 0) +
                                     p.get("diesel_carbon", 0)),
            "unit_area_energy": lambda: (p["total_tce"] / p["building_area"]
                                         if p.get("building_area", 0) > 0 else 0),
            "equipment_annual_power": lambda: (p["power_kw"] * p["quantity"] *
                                               p.get("hours", 8400) *
                                               p.get("load_factor", 0.8) / 10000),
        }

        if formula_id not in calculations:
            return {
                "success": False,
                "error": f"公式 '{formula_id}' 在白名单中但未实现计算逻辑",
                "formula": formula,
            }

        try:
            result = calculations[formula_id]()
        except ZeroDivisionError:
            return {
                "success": False,
                "error": f"公式 '{formula_id}' 计算时除零错误",
                "formula": formula,
            }

        return {
            "success": True,
            "result": round(result, 6),
            "formula": formula,
            "audit": {
                "formula_id": formula_id,
                "formula_name": formula["name"],
                "expression": formula["formula"],
                "parameters_used": {k: params.get(k, "N/A") for k in required_params},
                "result": round(result, 6),
                "unit": formula["unit"],
                "source": formula["source"],
                "timestamp": None,  # 由调用方填入
            },
        }
