"""
XLSX 计算表生成 — 包含公式白名单审计信息
配合 DOCX 报告输出，提供完整的计算过程追溯
"""
from pathlib import Path
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

from ..utils.constants import FORMULA_WHITELIST


def generate_calculation_xlsx(
    output_path: Path,
    project_context: dict,
    formula_results: dict[str, dict],
) -> Path:
    """
    生成节能报告计算表 (XLSX)。

    Sheets:
      1. 计算公式清单：白名单公式的完整审计信息
      2. 能源消耗计算：各能源品种消耗量和折标煤
      3. 碳排放计算：各排放源的碳排放量
    """
    wb = Workbook()

    # ── Sheet 1: 公式清单 ──
    ws1 = wb.active
    ws1.title = "计算公式清单"
    _write_formula_sheet(ws1, formula_results)

    # ── Sheet 2: 能源消耗计算 ──
    ws2 = wb.create_sheet("能源消耗计算")
    _write_energy_sheet(ws2, project_context, formula_results)

    # ── Sheet 3: 碳排放计算 ──
    ws3 = wb.create_sheet("碳排放计算")
    _write_carbon_sheet(ws3, project_context, formula_results)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return output_path


def generate_markdown_report(
    output_path: Path,
    project_context: dict,
    section_contents: dict[str, str],
    formula_results: dict[str, dict],
) -> Path:
    """生成 Markdown 格式报告"""
    lines = []
    proj = project_context.get("project", {})
    name = proj.get("name", project_context.get("project_name", "未命名"))

    lines.append(f"# {name} 节能报告")
    lines.append("")
    lines.append(f"**建设单位**：{proj.get('owner', '')}  ")
    lines.append(f"**建设地点**：{proj.get('location', '')}  ")
    lines.append(f"**编制日期**：{datetime.now().strftime('%Y年%m月%d日')}  ")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 目录
    lines.append("## 目录")
    for i, (sec_name, _) in enumerate(section_contents.items(), 1):
        lines.append(f"{i}. [{sec_name}](#{sec_name.replace(' ', '-')})")
    lines.append("")
    lines.append("---")
    lines.append("")

    # 各章节
    for sec_name, content in section_contents.items():
        lines.append(f"## {sec_name}")
        lines.append("")
        lines.append(content)
        lines.append("")
        lines.append("---")
        lines.append("")

    # 计算审计附录
    lines.append("## 附录：计算审计信息")
    lines.append("")
    lines.append("以下数值由系统计算引擎根据白名单公式生成，未经人工修改。")
    lines.append("")
    lines.append("| 公式ID | 公式名称 | 表达式 | 参数 | 结果 | 单位 | 出处 |")
    lines.append("|--------|---------|--------|------|------|------|------|")
    for fid, fr in formula_results.items():
        audit = fr.get("audit", {})
        formula = fr.get("formula", {})
        params_str = ", ".join(f"{k}={v}" for k, v in audit.get("parameters_used", {}).items())
        lines.append(
            f"| {fid} | {formula.get('name', '')} | {formula.get('formula', '')} "
            f"| {params_str} | {audit.get('result', '')} | {formula.get('unit', '')} "
            f"| {formula.get('source', '')} |"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path


# ── Sheet writers ──

HEADER_FONT = Font(name="黑体", size=11, bold=True)
HEADER_FILL = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
HEADER_FONT_WHITE = Font(name="黑体", size=11, bold=True, color="FFFFFF")
NORMAL_FONT = Font(name="宋体", size=10)
THIN_BORDER = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"), bottom=Side(style="thin"),
)


def _write_formula_sheet(ws, formula_results: dict):
    headers = ["公式ID", "公式名称", "表达式", "参数取值", "计算结果", "单位", "出处", "状态"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = HEADER_FONT_WHITE
        cell.fill = HEADER_FILL
        cell.border = THIN_BORDER
        cell.alignment = Alignment(horizontal="center")

    row = 2
    for fid, fr in formula_results.items():
        audit = fr.get("audit", {})
        formula = fr.get("formula", {})
        params_str = "; ".join(f"{k}={v}" for k, v in audit.get("parameters_used", {}).items())

        values = [
            fid,
            formula.get("name", ""),
            formula.get("formula", ""),
            params_str,
            audit.get("result", ""),
            formula.get("unit", ""),
            formula.get("source", ""),
            "✓ 已验证" if fr.get("success") else f"✗ {fr.get('error', '')}",
        ]
        for col, v in enumerate(values, 1):
            cell = ws.cell(row=row, column=col, value=v)
            cell.font = NORMAL_FONT
            cell.border = THIN_BORDER
        row += 1

    # 列宽
    widths = [22, 18, 40, 35, 12, 10, 30, 20]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # 审计信息
    row += 1
    ws.cell(row=row, column=1, value="审计信息").font = HEADER_FONT
    row += 1
    ws.cell(row=row, column=1, value=f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    row += 1
    ws.cell(row=row, column=1, value=f"白名单公式总数: {len(FORMULA_WHITELIST)}")
    row += 1
    ws.cell(row=row, column=1, value=f"本次执行公式数: {len(formula_results)}")
    row += 1
    failed = sum(1 for fr in formula_results.values() if not fr.get("success"))
    ws.cell(row=row, column=1, value=f"执行失败数: {failed}")


def _write_energy_sheet(ws, project_context: dict, formula_results: dict):
    headers = ["能源种类", "年消耗量", "单位", "折标系数", "折标煤(tce)", "公式来源"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = HEADER_FONT_WHITE
        cell.fill = HEADER_FILL
        cell.border = THIN_BORDER

    energy_data = [
        ("电力", project_context.get("electricity_kwh", "0.00"), "万kWh",
         "1.229", project_context.get("electricity_tce", "0.00"), "GB/T 2589-2008"),
        ("天然气", project_context.get("natural_gas_m3", "0.00"), "万m³",
         "13.3", project_context.get("natural_gas_tce", "0.00"), "GB/T 2589-2008"),
        ("柴油", project_context.get("diesel_t", "0.00"), "t",
         "1.4571", project_context.get("diesel_tce", "0.00"), "GB/T 2589-2008"),
        ("耗水", project_context.get("water_t", "0.00"), "t",
         "2.571（等价值）", project_context.get("water_tce", "0.00"), "GB/T 2589-2008"),
    ]

    for row, (name, amount, unit, coeff, tce, src) in enumerate(energy_data, 2):
        for col, v in enumerate([name, amount, unit, coeff, tce, src], 1):
            cell = ws.cell(row=row, column=col, value=v)
            cell.font = NORMAL_FONT
            cell.border = THIN_BORDER

    # 合计行
    row = len(energy_data) + 2
    ws.cell(row=row, column=1, value="合计").font = Font(name="黑体", size=10, bold=True)
    ws.cell(row=row, column=5, value=project_context.get("total_tce", "0.00")).font = Font(name="黑体", size=10, bold=True)
    for col in range(1, 7):
        ws.cell(row=row, column=col).border = THIN_BORDER

    widths = [12, 14, 10, 16, 14, 22]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _write_carbon_sheet(ws, project_context: dict, formula_results: dict):
    headers = ["排放源", "活动数据", "排放因子", "单位", "碳排放量(t-CO₂)", "排放类型", "因子来源"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = HEADER_FONT_WHITE
        cell.fill = HEADER_FILL
        cell.border = THIN_BORDER

    carbon_data = [
        ("电力", project_context.get("electricity_kwh", "0.00"),
         "6.379", "t-CO₂/万kWh", project_context.get("electricity_carbon", "0.00"),
         "间接排放", "广东省2021年电网"),
        ("天然气", project_context.get("natural_gas_m3", "0.00"),
         "21.867219", "t-CO₂/万m³", project_context.get("natural_gas_carbon", "0.00"),
         "直接排放", "IPCC + 天然气碳排放因子"),
        ("柴油", project_context.get("diesel_t", "0.00"),
         "3.2094531", "t-CO₂/t", project_context.get("diesel_carbon", "0.00"),
         "直接排放", "IPCC + 柴油碳排放因子"),
    ]

    for row, (name, amount, factor, unit, carbon, etype, src) in enumerate(carbon_data, 2):
        for col, v in enumerate([name, amount, factor, unit, carbon, etype, src], 1):
            cell = ws.cell(row=row, column=col, value=v)
            cell.font = NORMAL_FONT
            cell.border = THIN_BORDER

    row = len(carbon_data) + 2
    ws.cell(row=row, column=1, value="合计").font = Font(name="黑体", size=10, bold=True)
    ws.cell(row=row, column=5, value=project_context.get("total_carbon", "0.00")).font = Font(name="黑体", size=10, bold=True)
    for col in range(1, 8):
        ws.cell(row=row, column=col).border = THIN_BORDER

    widths = [12, 14, 14, 16, 16, 12, 30]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
