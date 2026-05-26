from fastapi import APIRouter

from ..services.calculation_engine import CalculationEngine
from ..utils.constants import DEFAULT_ENERGY_COEFFICIENTS, CARBON_EMISSION_FACTORS, FORMULA_WHITELIST

router = APIRouter(prefix="/api/v1/calc", tags=["calculation"])
engine = CalculationEngine()


@router.post("/building-stats")
async def calc_building_stats(data: dict):
    """
    建筑面积统计聚合——由代码计算，非LLM。
    输入: {"buildings": [{...建筑数据...}, ...]}
    输出: 按建筑类型分组的面积汇总
    """
    buildings = data.get("buildings", [])
    if not buildings:
        return {"error": "无建筑数据"}

    # 按建筑类型分组
    by_type: dict[str, dict] = {}
    total_rongji = 0.0
    total_bujirongji = 0.0
    total_area = 0.0
    total_base = 0.0

    for b in buildings:
        btype = b.get("建筑类型", "其他")
        if btype not in by_type:
            by_type[btype] = {
                "type": btype,
                "count": 0,
                "area_rongji": 0.0,
                "area_bujirongji": 0.0,
                "area_total": 0.0,
                "base_area": 0.0,
            }

        # 解析数值
        def _f(key):
            try:
                v = str(b.get(key, "0")).replace(",", "").replace("-", "0")
                return float(v) if v else 0.0
            except (ValueError, TypeError):
                return 0.0

        rongji = _f("建筑面积/㎡-容积率")
        bujirongji = _f("不计容积率")
        total = _f("总和")
        base = _f("基底面积m2")

        by_type[btype]["count"] += 1
        by_type[btype]["area_rongji"] += rongji
        by_type[btype]["area_bujirongji"] += bujirongji
        by_type[btype]["area_total"] += total
        by_type[btype]["base_area"] += base

        total_rongji += rongji
        total_bujirongji += bujirongji
        total_area += total
        total_base += base

    result = {
        "groups": [
            {
                "建筑类型": g["type"],
                "建筑数量": g["count"],
                "容积率面积(㎡)": round(g["area_rongji"], 2),
                "不计容积率面积(㎡)": round(g["area_bujirongji"], 2),
                "总建筑面积(㎡)": round(g["area_total"], 2),
                "基底面积(㎡)": round(g["base_area"], 2),
            }
            for g in sorted(by_type.values(), key=lambda x: -x["area_total"])
        ],
        "汇总": {
            "总容积率面积": round(total_rongji, 2),
            "总不计容积率面积": round(total_bujirongji, 2),
            "总建筑面积": round(total_area, 2),
            "总基底面积": round(total_base, 2),
            "建筑总数量": len(buildings),
        },
        "计算说明": "以上数值由系统计算引擎聚合，非AI生成。",
    }
    return result


@router.get("/formulas")
async def get_formulas():
    """返回系统内置公式白名单——这些计算由代码执行，100%可信任"""
    formulas = []
    for fid, f in FORMULA_WHITELIST.items():
        formulas.append({
            "id": fid,
            "name": f["name"],
            "formula": f["formula"],
            "parameters": f["parameters"],
            "unit": f["unit"],
            "source": f["source"],
            "description": f["description"],
        })
    return {
        "formulas": formulas,
        "total": len(formulas),
        "message": "以下公式均由计算引擎代码执行，非LLM生成，可100%信任其计算结果。",
    }


@router.get("/coefficients")
async def get_coefficients():
    return {
        "energy_coefficients": DEFAULT_ENERGY_COEFFICIENTS,
        "carbon_factors": CARBON_EMISSION_FACTORS,
    }


@router.post("/tce")
async def calc_tce(energy_type: str, amount: float):
    result = engine.tce(energy_type, amount)
    return {
        "energy_type": energy_type,
        "amount": amount,
        "tce": result,
        "unit": "tce",
    }


@router.post("/carbon")
async def calc_carbon(energy_type: str, amount: float):
    result = engine.carbon(energy_type, amount)
    return {
        "energy_type": energy_type,
        "amount": amount,
        "carbon": result,
        "unit": "t-CO2",
    }


@router.post("/project-summary")
async def calc_project_summary(data: dict[str, str]):
    summary = engine.calculate_total(data)
    return {
        "electricity_kwh": summary.electricity_kwh,
        "natural_gas_m3": summary.natural_gas_m3,
        "diesel_t": summary.diesel_t,
        "water_t": summary.water_t,
        "electricity_tce": summary.electricity_tce,
        "natural_gas_tce": summary.natural_gas_tce,
        "diesel_tce": summary.diesel_tce,
        "water_tce": summary.water_tce,
        "total_tce": summary.total_tce,
        "electricity_carbon": summary.electricity_carbon,
        "natural_gas_carbon": summary.natural_gas_carbon,
        "diesel_carbon": summary.diesel_carbon,
        "total_carbon": summary.total_carbon,
        "unit_product_energy": summary.unit_product_energy,
        "unit_area_energy": summary.unit_area_energy,
    }
