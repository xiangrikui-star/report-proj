from pathlib import Path
from io import BytesIO

from ..config import settings


# ── 对标成熟节能报告的完整目录结构 ──
# 每个 section 条目可以是 tuple (编号, 标题) 或带子目的 dict: {"number": "x.x", "title": "标题", "subsections": [...]}
REPORT_STRUCTURE = [
    {
        "number": "1",
        "title": "项目概况",
        "subsections": [
            {"number": "1.1", "title": "项目建设情况", "subsections": [
                ("1.1.1", "项目建设单位基本情况"),
                ("1.1.2", "项目建设情况"),
            ]},
            ("1.2", "分析评价范围"),
            {"number": "1.3", "title": "报告编制情况", "subsections": [
                ("1.3.1", "工作简况"),
                ("1.3.2", "指标优化情况"),
                ("1.3.3", "建设方案调整情况"),
                ("1.3.4", "主要节能措施及节能效果"),
            ]},
        ],
    },
    {
        "number": "2",
        "title": "分析评价依据",
        "subsections": [
            {"number": "2.1", "title": "相关法规、政策依据", "subsections": [
                ("2.1.1", "国家现行的法律、法规"),
                ("2.1.2", "地方相关法律法规和规划"),
                ("2.1.3", "产业政策和准入条件"),
            ]},
            ("2.2", "相关标准和规范"),
            ("2.3", "相关支撑文件"),
        ],
    },
    {
        "number": "3",
        "title": "项目建设及运营方案节能降碳分析和比选",
        "subsections": [
            {"number": "3.1", "title": "建设方案节能分析比选", "subsections": [
                ("3.1.1", "项目建设方案"),
                ("3.1.2", "建设方案比选"),
                ("3.1.3", "建设方案分析"),
            ]},
            {"number": "3.2", "title": "总平面图布置节能比选分析评价", "subsections": [
                ("3.2.1", "项目总平面布置情况"),
                ("3.2.2", "交通组织"),
                ("3.2.3", "竖向设计"),
                ("3.2.4", "消防设计"),
                ("3.2.5", "绿化设计"),
                ("3.2.6", "总平面布置节能分析"),
            ]},
            {"number": "3.3", "title": "主要用能工艺（生产工序）节能分析评价", "subsections": [
                ("3.3.1", "项目主要生产工序内容"),
                ("3.3.2", "项目生产工艺节能分析"),
                ("3.3.3", "项目生产工序节能评价"),
            ]},
            {"number": "3.4", "title": "主要用能设备节能比选分析评价", "subsections": [
                ("3.4.1", "主要生产设备节能比选分析"),
                ("3.4.2", "通用设备节能分析评价"),
                ("3.4.3", "项目主要工艺设备调查"),
            ]},
            {"number": "3.5", "title": "辅助生产和附属生产设施节能分析评价", "subsections": [
                ("3.5.1", "建筑系统节能"),
                ("3.5.2", "空调系统"),
                ("3.5.3", "通风系统"),
                ("3.5.4", "压缩空气及氮气系统"),
                ("3.5.5", "照明系统"),
                ("3.5.6", "给排水系统"),
                ("3.5.7", "插座系统"),
                ("3.5.8", "电梯"),
                ("3.5.9", "厂内运输"),
                ("3.5.10", "废气处理系统"),
                ("3.5.11", "供配电系统"),
            ]},
            ("3.6", "绿色建筑方案节能分析评价"),
            ("3.7", "能源计量器具配备方案"),
            ("3.8", "本章小结"),
        ],
    },
    {
        "number": "4",
        "title": "项目能源消费情况",
        "subsections": [
            {"number": "4.1", "title": "项目能源消费情况", "subsections": [
                ("4.1.1", "项目用电量"),
                ("4.1.2", "项目天然气消耗量"),
                ("4.1.3", "项目新鲜水消耗量"),
                ("4.1.4", "项目输入、输出能源折标系数"),
                ("4.1.5", "项目年能源消费量汇总"),
            ]},
            {"number": "4.2", "title": "项目主要能效指标", "subsections": [
                ("4.2.1", "单位产品能耗指标计算"),
                ("4.2.2", "项目产值和工业增加值能耗计算"),
            ]},
            ("4.3", "项目能效水平评价"),
            ("4.4", "本章评估小结"),
        ],
    },
    {
        "number": "5",
        "title": "项目碳排放情况",
        "subsections": [
            {"number": "5.1", "title": "项目碳排放总量", "subsections": [
                ("5.1.1", "碳排放量计算方法"),
                ("5.1.2", "项目总碳排放量"),
                ("5.1.3", "项目工业生产碳排放量"),
            ]},
            {"number": "5.2", "title": "项目碳排放强度指标", "subsections": [
                ("5.2.1", "单位产品碳排放量"),
                ("5.2.2", "碳排放量强度"),
            ]},
            ("5.3", "项目碳排放水平评价"),
            ("5.4", "本章小结"),
        ],
    },
    {
        "number": "6",
        "title": "项目拟采取的节能降碳措施",
        "subsections": [
            {"number": "6.1", "title": "节能技术措施", "subsections": [
                ("6.1.1", "项目已采用的节能降碳技术措施"),
                ("6.1.2", "项目拟采用的节能降碳技术措施"),
                ("6.1.3", "项目节能降碳措施论证"),
            ]},
            ("6.2", "节能管理方案"),
            ("6.3", "本章小结"),
        ],
    },
    {
        "number": "7",
        "title": "项目实施对所在地完成节能降碳目标任务的影响分析",
        "subsections": [
            {"number": "7.1", "title": "对所在地完成节能目标任务的影响分析", "subsections": [
                ("7.1.1", "所在地能耗增量控制目标"),
                ("7.1.2", "对所在地完成能耗增量控制目标的影响分析"),
                ("7.1.3", "对所在地完成能耗强度降低目标的影响分析"),
            ]},
            {"number": "7.2", "title": "对所在地完成降碳目标任务的影响分析", "subsections": [
                ("7.2.1", "所在地碳排放增量控制目标"),
                ("7.2.2", "对所在地完成碳排放增量控制目标的影响分析"),
                ("7.2.3", "对所在地完成碳排放强度降低目标的影响分析"),
            ]},
            ("7.3", "对所在地完成煤炭消费减量替代目标的影响分析"),
            ("7.4", "本章小结"),
        ],
    },
    {
        "number": "8",
        "title": "结论",
        "subsections": [],
    },
    {
        "number": "9",
        "title": "附录、附件内容",
        "subsections": [
            ("附件1", "项目备案证"),
            ("附件2", "项目地理位置图"),
            ("附件3", "项目平面布置图"),
            ("附件4", "地块现状照片"),
            ("附件5", "项目用能设备一览表"),
            ("附件6", "能量计量器具一览表"),
            ("附件7", "能量平衡表"),
            ("附件8", "能量平衡图"),
        ],
    },
]


def _normalize_subsections(items: list) -> list[dict]:
    """统一将 tuple 和 dict 格式的子节转为 dict 列表"""
    result = []
    for item in items:
        if isinstance(item, tuple):
            result.append({"number": item[0], "title": item[1], "subsections": []})
        else:
            result.append(item)
    return result


class TemplateEngine:
    def __init__(self, templates_dir: Path = None):
        self.templates_dir = templates_dir or Path(__file__).parent.parent.parent / "templates"
        self.templates_dir.mkdir(parents=True, exist_ok=True)

    # ── 完整报告渲染 ──

    def render_full_report(self, sections: dict[str, str], project_context: dict) -> BytesIO:
        from docx import Document
        from docx.shared import Pt, Cm
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        doc = Document()

        self._setup_styles(doc)
        section = doc.sections[0]
        section.page_width = Cm(21)
        section.page_height = Cm(29.7)
        section.top_margin = Cm(2.54)
        section.bottom_margin = Cm(2.54)
        section.left_margin = Cm(3.18)
        section.right_margin = Cm(3.18)

        # 封面、项目信息页、摘要
        self._render_cover_page(doc, project_context)
        self._render_project_info_page(doc, project_context)
        self._render_abstract(doc, project_context, sections)
        self._render_toc_placeholder(doc)

        # ── 逐章渲染（支持3级目录）──
        for ch in REPORT_STRUCTURE:
            ch_num = ch["number"]
            ch_title = ch["title"]
            full_title = f"第{ch_num}章 {ch_title}" if ch_num.isdigit() else ch_title
            doc.add_heading(full_title, level=1)

            # 章节正文（AI/计算生成的内容）
            ch_content = self._find_section_content(sections, ch_title, ch_num)
            if ch_content:
                self._render_markdown_to_doc(doc, ch_content)
            else:
                doc.add_paragraph("（待补充。请上传相关项目资料并启用AI辅助撰写。）")

            # 渲染子节（支持3级：1.1 下包含 1.1.1, 1.1.2）
            subs = _normalize_subsections(ch["subsections"])
            self._render_subsections(doc, sections, subs)

            doc.add_page_break()

        output = BytesIO()
        doc.save(output)
        output.seek(0)
        return output

    def _render_subsections(self, doc, sections: dict, subs: list[dict], indent_level: int = 0):
        """递归渲染子节，支持3级目录"""
        for sub in subs:
            sub_num = sub["number"]
            sub_title = sub["title"]
            level = 2 if indent_level == 0 else 3

            heading_text = f"{sub_num} {sub_title}" if sub_num.startswith("附件") else sub_title
            doc.add_heading(heading_text, level=level)

            sub_content = self._find_section_content(sections, sub_title, sub_num)
            if sub_content:
                self._render_markdown_to_doc(doc, sub_content)
            else:
                doc.add_paragraph("（待补充）")

            # 递归处理子-子节
            children = _normalize_subsections(sub.get("subsections", []))
            if children:
                self._render_subsections(doc, sections, children, indent_level + 1)

    def _find_section_content(self, sections: dict[str, str], title: str, number: str) -> str:
        """从 sections 中匹配章节内容"""
        for key, content in sections.items():
            if title == key or title in key:
                return content
        for key, content in sections.items():
            if number in key:
                return content
        for key, content in sections.items():
            if any(w in key for w in title.split()):
                return content
        return ""

    # ── 封面 ──

    def _render_cover_page(self, doc, ctx: dict):
        from docx.shared import Pt, Cm, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from datetime import datetime

        for _ in range(6):
            doc.add_paragraph()

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run("固定资产投资项目")
        run.font.size = Pt(18)
        run.bold = True
        run.font.name = "黑体"

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run("节 能 报 告")
        run.font.size = Pt(26)
        run.bold = True
        run.font.name = "黑体"

        doc.add_paragraph()
        doc.add_paragraph()

        proj_name = ctx.get("project", {}).get("name", "") or ctx.get("project_name", "未命名项目")
        self._cover_info_line(doc, "项目名称", proj_name)
        owner = ctx.get("project", {}).get("owner", "") or "待补充"
        self._cover_info_line(doc, "建设单位", owner)
        self._cover_info_line(doc, "编制单位", owner)

        doc.add_paragraph()
        doc.add_paragraph()

        today = datetime.now().strftime("%Y年%m月")
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(today)
        run.font.size = Pt(14)
        run.font.name = "宋体"

        doc.add_page_break()

    def _cover_info_line(self, doc, label: str, value: str):
        from docx.shared import Pt
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(f"{label}：{value}")
        run.font.size = Pt(14)
        run.font.name = "宋体"

    # ── 项目信息页 ──

    def _render_project_info_page(self, doc, ctx: dict):
        from docx.shared import Pt
        doc.add_heading("项目基本信息", level=0)
        proj = ctx.get("project", {})
        info_lines = [
            ("项目名称", proj.get("name", ctx.get("project_name", "待补充"))),
            ("建设单位", proj.get("owner", "待补充")),
            ("统一社会信用代码", proj.get("owner_code", "待补充")),
            ("建设地点", proj.get("location", "待补充")),
            ("建设性质", proj.get("project_type", "待补充")),
            ("行业类型", proj.get("industry_type", "待补充")),
            ("建筑面积", f"{proj.get('building_area', '')} m²" if proj.get("building_area") else "待补充"),
            ("用地面积", f"{proj.get('site_area', '')} m²" if proj.get("site_area") else "待补充"),
        ]
        for label, value in info_lines:
            p = doc.add_paragraph()
            run = p.add_run(f"{label}：{value}")
            run.font.size = Pt(12)
            run.font.name = "宋体"

        doc.add_paragraph()
        p = doc.add_paragraph()
        run = p.add_run("编制人员")
        run.font.size = Pt(12)
        run.bold = True
        for role, person in [("项目负责人", "（待签）"), ("报告编制人", "（待签）"), ("报告审核人", "（待签）")]:
            p = doc.add_paragraph()
            run = p.add_run(f"{role}：{person}")
            run.font.size = Pt(12)

        doc.add_page_break()

    # ── 项目摘要 ──

    def _render_abstract(self, doc, ctx: dict, sections: dict):
        from docx.shared import Pt
        doc.add_heading("项目摘要表", level=0)

        proj = ctx.get("project", {})
        abstract_data = [
            ("项目名称", proj.get("name", ctx.get("project_name", ""))),
            ("建设单位", proj.get("owner", "")),
            ("建设地点", proj.get("location", "")),
            ("建设性质", proj.get("project_type", "")),
            ("建筑面积", f"{proj.get('building_area', '')} m²"),
            ("综合能耗（当量值）", f"{ctx.get('total_tce', '0.00')} tce"),
            ("碳排放总量", f"{ctx.get('total_carbon', '0.00')} t-CO₂"),
            ("节能审查结论", "本项目符合国家及地方节能法规要求，建议通过节能审查。"),
        ]
        table = doc.add_table(rows=len(abstract_data), cols=2)
        table.style = "Light Grid Accent 1"
        for i, (label, value) in enumerate(abstract_data):
            row = table.rows[i]
            row.cells[0].text = label
            row.cells[1].text = str(value)
            for cell in row.cells:
                for p in cell.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(10)

        doc.add_page_break()

    # ── 目录占位 ──

    def _render_toc_placeholder(self, doc):
        from docx.shared import Pt
        doc.add_heading("目  录", level=0)
        for ch in REPORT_STRUCTURE:
            p = doc.add_paragraph()
            prefix = f"第{ch['number']}章 " if ch['number'].isdigit() else ""
            run = p.add_run(f"{prefix}{ch['title']}")
            run.font.size = Pt(12)
            run.bold = True

            subs = _normalize_subsections(ch.get("subsections", []))
            self._render_toc_subs(doc, subs, 0)

        doc.add_page_break()

    def _render_toc_subs(self, doc, subs: list[dict], indent: int):
        from docx.shared import Pt
        for sub in subs:
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Pt(20 + indent * 15)
            run = p.add_run(f"{sub['number']}  {sub['title']}")
            run.font.size = Pt(11) if indent == 0 else Pt(10)
            children = _normalize_subsections(sub.get("subsections", []))
            if children:
                self._render_toc_subs(doc, children, indent + 1)

    # ── 样式初始化 ──

    def _setup_styles(self, doc):
        from docx.shared import Pt, RGBColor
        from docx.oxml.ns import qn

        style = doc.styles["Normal"]
        style.font.name = "宋体"
        style.font.size = Pt(12)
        style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
        style.paragraph_format.line_spacing = 1.5

        for level, size in [(1, 16), (2, 14), (3, 12)]:
            hs = doc.styles[f"Heading {level}"]
            hs.font.name = "黑体"
            hs.font.size = Pt(size)
            hs.font.bold = True
            hs.font.color.rgb = RGBColor(0, 0, 0)
            hs.element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
            if level == 1:
                hs.paragraph_format.space_before = Pt(18)
                hs.paragraph_format.space_after = Pt(12)
            else:
                hs.paragraph_format.space_before = Pt(6)
                hs.paragraph_format.space_after = Pt(6)

    # ── Markdown to DOCX 渲染 ──

    def _render_markdown_to_doc(self, doc, text: str):
        from docx.shared import Pt

        lines = text.split("\n")
        i = 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                i += 1
                continue

            if line.startswith("### "):
                doc.add_heading(line[4:].strip(), level=3)
                i += 1
                continue
            if line.startswith("## "):
                doc.add_heading(line[3:].strip(), level=2)
                i += 1
                continue
            if line.strip().startswith("|") and line.strip().endswith("|"):
                table_lines = []
                while i < len(lines) and lines[i].strip().startswith("|"):
                    table_lines.append(lines[i].strip())
                    i += 1
                self._render_table(doc, table_lines)
                continue
            if line.strip().startswith("- ") or line.strip().startswith("* "):
                doc.add_paragraph(self._strip_marks(line.strip()[2:]), style="List Bullet")
                i += 1
                continue

            doc.add_paragraph(self._strip_marks(line))
            i += 1

    def _render_table(self, doc, table_lines: list[str]):
        from docx.shared import Pt

        rows = []
        for tl in table_lines:
            if tl.startswith("|") and tl.endswith("|"):
                rows.append([c.strip() for c in tl[1:-1].split("|")])
        if len(rows) < 2:
            return

        data_rows = [rows[0]]
        for r in rows[1:]:
            if all(set(c) <= {"-", ":", " "} or c == "" for c in r):
                continue
            data_rows.append(r)
        if not data_rows:
            return

        table = doc.add_table(rows=len(data_rows), cols=len(data_rows[0]))
        table.style = "Light Grid Accent 1"
        for ri, row in enumerate(data_rows):
            for ci, cell_text in enumerate(row):
                if ci < len(table.rows[ri].cells):
                    cell = table.rows[ri].cells[ci]
                    cell.text = cell_text
                    for p in cell.paragraphs:
                        for r in p.runs:
                            r.font.size = Pt(9)
        doc.add_paragraph()

    def _strip_marks(self, text: str) -> str:
        import re
        return re.sub(r"\*\*(.*?)\*\*", r"\1", text)

    # ── 默认模板（向后兼容）──

    def render_section(self, template_name: str, context: dict) -> BytesIO:
        from docx import Document

        template_path = self.templates_dir / template_name
        output = BytesIO()

        if template_path.exists():
            from docxtpl import DocxTemplate
            doc = DocxTemplate(str(template_path))
            doc.render(context)
            doc.save(output)
        else:
            doc = Document()
            title = context.get("title", "")
            if title:
                doc.add_heading(title, level=1)
            for key, value in context.items():
                if key == "title":
                    continue
                if isinstance(value, list):
                    doc.add_heading(key, level=2)
                    for item in value:
                        if isinstance(item, dict):
                            doc.add_paragraph(f"{item.get('key', '')}: {item.get('value', '')}")
                        else:
                            doc.add_paragraph(str(item), style="List Bullet")
                else:
                    doc.add_paragraph(f"{key}: {value}")
            doc.save(output)

        output.seek(0)
        return output

    def create_default_template(self) -> Path:
        from docx import Document
        from docx.shared import Pt

        template_path = self.templates_dir / "节能报告模板-标准版.docx"
        if template_path.exists():
            return template_path

        doc = Document()
        style = doc.styles["Normal"]
        style.font.name = "宋体"
        style.font.size = Pt(12)

        doc.add_heading("{{ project_name }}", level=0)

        for ch in REPORT_STRUCTURE:
            doc.add_heading(f"第{ch['number']}章 {ch['title']}", level=1)
            subs = _normalize_subsections(ch.get("subsections", []))
            self._add_template_subs(doc, subs)

        doc.save(str(template_path))
        return template_path

    def _add_template_subs(self, doc, subs: list[dict]):
        for sub in subs:
            doc.add_heading(f"{sub['number']} {sub['title']}", level=2)
            children = _normalize_subsections(sub.get("subsections", []))
            for child in children:
                doc.add_heading(f"{child['number']} {child['title']}", level=3)
                doc.add_paragraph(f"{{{{ {child['number'].replace('.', '_')} }}}}")
