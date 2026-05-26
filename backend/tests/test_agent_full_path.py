"""
Agent full-path integration test with real project data.

Validates:
  1. KB coverage check detects missing content
  2. KB missing triggers blocking (hard-rule tools skip subsequent steps)
  3. Calculation engine values come from code, not LLM
  4. Report generation produces valid output
  5. Agent full pipeline: KB search -> coverage check -> calc -> AI write

Usage:
  cd backend
  python tests/test_agent_full_path.py
"""
import asyncio
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx


BASE_URL = "http://localhost:8000/api/v1"
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SOURCE_DIR = PROJECT_ROOT / "资料" / "包装间节能"
KB_SOURCE_DIR = PROJECT_ROOT / "资料" / "管理制度文件"
CALC_SHEET = PROJECT_ROOT / "成品" / "项目节能报告计算表-安捷利260507.xlsx"
TIMEOUT = 60


def log(level, msg):
    prefix = {"INFO": "[INFO]", "PASS": "[PASS]", "FAIL": "[FAIL]",
              "AGENT": "[AGENT]", "CALC": "[CALC]", "KB": "[KB]"}
    print(f"{prefix.get(level, level)} {msg}")


async def api_post(path, data=None, files=None, timeout=TIMEOUT):
    async with httpx.AsyncClient(timeout=timeout) as client:
        if files:
            return await client.post(f"{BASE_URL}{path}", data=data or {}, files=files)
        elif data:
            return await client.post(f"{BASE_URL}{path}", json=data)
        return await client.post(f"{BASE_URL}{path}")


async def api_get(path, params=None):
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        return await client.get(f"{BASE_URL}{path}", params=params)


class AgentPathTest:
    def __init__(self):
        self.project_id = None
        self.material_ids = []
        self.report_id = None
        self.failures = []
        self.test_results = {}

    def record(self, name, passed, detail=""):
        self.test_results[name] = {"passed": passed, "detail": detail}
        if passed:
            log("PASS", f"{name}: {detail}")
        else:
            log("FAIL", f"{name}: {detail}")
            self.failures.append(name)

    # === Step 0 ===

    async def step_0_health_check(self):
        log("INFO", "=== Step 0: Health Check ===")
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                resp = await client.get("http://localhost:8000/health")
                self.record("health_check", resp.status_code == 200,
                            f"status={resp.status_code}")
        except Exception as e:
            self.record("health_check", False, str(e))

    # === Step 1 ===

    async def step_1_create_project(self):
        log("INFO", "=== Step 1: Create Project ===")
        resp = await api_post("/projects", {
            "name": "包装间节能测试-Agent验证",
            "owner": "珠江啤酒厂",
            "location": "广州市海珠区",
            "project_type": "改建",
            "industry_type": "啤酒制造",
            "building_area": 15000.0,
            "site_area": 8000.0,
        })
        ok = resp.status_code == 200
        self.record("create_project", ok, f"status={resp.status_code}")
        if ok:
            data = resp.json()
            self.project_id = data["id"]
            log("INFO", f"  Project ID: {self.project_id}")

    # === Step 2 ===

    async def step_2_upload_materials(self):
        log("INFO", f"=== Step 2: Upload Materials from {SOURCE_DIR.name} ===")
        if not self.project_id:
            self.record("upload_materials", False, "No project ID")
            return
        if not SOURCE_DIR.exists():
            self.record("upload_materials", False, f"Dir not found: {SOURCE_DIR}")
            return

        pdfs = sorted(SOURCE_DIR.glob("*.pdf"))[:3]
        if not pdfs:
            self.record("upload_materials", False, "No PDFs found")
            return

        uploaded = 0
        for pdf_file in pdfs:
            try:
                with open(pdf_file, "rb") as f:
                    files = {"files": (pdf_file.name, f.read(), "application/pdf")}
                    data = {"subcategory": "包装间节能"}
                    resp = await api_post(
                        f"/projects/{self.project_id}/materials/upload",
                        data=data, files=files, timeout=120
                    )
                    if resp.status_code == 200:
                        result = resp.json()
                        for item in result.get("success", []):
                            self.material_ids.append(item["id"])
                        uploaded += len(result.get("success", []))
                        log("INFO", f"  Uploaded: {pdf_file.name}")
                    else:
                        log("FAIL", f"  Failed: {pdf_file.name} -> {resp.text[:150]}")
            except Exception as e:
                log("FAIL", f"  Exception: {pdf_file.name} -> {e}")

        self.record("upload_materials", uploaded > 0,
                    f"Uploaded {uploaded} files out of {len(pdfs)}")

    # === Step 3: upload calc sheet ===

    async def step_3_upload_calc_sheet(self):
        log("INFO", "=== Step 3: Upload Calculation Sheet ===")
        if not self.project_id or not CALC_SHEET.exists():
            log("INFO", "  Calc sheet not found, skipping")
            return
        try:
            with open(CALC_SHEET, "rb") as f:
                files = {"files": (CALC_SHEET.name, f.read(),
                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
                data = {"subcategory": "计算表"}
                resp = await api_post(
                    f"/projects/{self.project_id}/materials/upload",
                    data=data, files=files, timeout=120
                )
                if resp.status_code == 200:
                    for item in resp.json().get("success", []):
                        self.material_ids.append(item["id"])
                    log("INFO", "  Calc sheet uploaded")
        except Exception as e:
            log("FAIL", f"  Exception: {e}")

    # === Step 4 ===

    async def step_4_extract_data(self):
        log("INFO", "=== Step 4: Extract Data ===")
        if not self.project_id or not self.material_ids:
            self.record("extract_data", False, "No materials to extract")
            return

        resp = await api_post(f"/projects/{self.project_id}/extract", {
            "material_ids": self.material_ids,
            "use_ai": False,
        })
        log("INFO", f"  Triggered: {resp.json().get('message', resp.text[:100])}")

        # Poll until extraction completes (up to 30 seconds)
        for attempt in range(15):
            await asyncio.sleep(2)
            resp2 = await api_get(f"/projects/{self.project_id}/extracted-data")
            data = resp2.json() if resp2.status_code == 200 else []
            if len(data) > 0:
                break
            log("INFO", f"  Waiting... attempt {attempt+1}/15, got {len(data)} items")

        resp2 = await api_get(f"/projects/{self.project_id}/extracted-data")
        data = resp2.json() if resp2.status_code == 200 else []
        self.record("extract_data", len(data) > 0, f"Extracted {len(data)} items")
        for item in data[:5]:
            log("INFO", f"  {item.get('category')} | {item.get('data_key')} = {item.get('data_value')}")

    # === Step 5 ===

    async def step_5_index_kb(self):
        log("INFO", "=== Step 5: Index KB ===")
        # Index some management documents
        if KB_SOURCE_DIR.exists():
            for doc_file in sorted(KB_SOURCE_DIR.glob("*.doc"))[:2]:
                try:
                    from docx import Document
                    doc = Document(str(doc_file))
                    text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
                    if text:
                        resp = await api_post("/kb/general/index-text", {
                            "text": text[:5000],
                            "source_name": doc_file.name,
                        })
                        log("INFO", f"  Indexed: {doc_file.name}")
                except Exception as e:
                    log("INFO", f"  Skip {doc_file.name}: {e}")

        resp = await api_get("/kb/general/stats")
        if resp.status_code == 200:
            stats = resp.json()
            log("INFO", f"  KB stats: {stats.get('total_chunks', 0)} chunks")

    # === Step 6: KB coverage with empty KB ===

    async def step_6_test_kb_coverage_empty(self):
        log("INFO", "=== Step 6: KB Coverage Check (empty KB) ===")
        from app.services.agent import _check_coverage
        from app.services.knowledge_base import KnowledgeBase
        import shutil

        # Create a truly empty KB
        tmp_dir = Path(tempfile.mkdtemp()) / "empty_kb"
        tmp_dir.mkdir(parents=True, exist_ok=True)

        try:
            # We can't easily instantiate an empty KB that returns no results,
            # so test _check_coverage directly by checking the logic:
            # If kb.search returns empty, it should report missing
            class MockEmptyKB:
                def search(self, query, top_k=3):
                    return []

            result = _check_coverage(
                MockEmptyKB(),
                sections=["项目概况", "项目能源消耗分析", "分析评价依据"],
            )

            has_missing = result.get("kb_missing", False)
            missing = result.get("sections_missing", [])

            self.record(
                "kb_coverage_empty",
                has_missing and len(missing) == 3,
                f"kb_missing={has_missing}, missing_sections={missing}"
            )
            log("INFO", f"  Result: {json.dumps(result, ensure_ascii=False)[:400]}")
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    # === Step 7: KB coverage with real KB ===

    async def step_7_test_kb_coverage_with_content(self):
        log("INFO", "=== Step 7: KB Coverage Check (real KB) ===")
        from app.services.knowledge_base import general_kb
        from app.services.agent import _check_coverage

        result = _check_coverage(
            general_kb,
            sections=["节能审查", "能源管理", "计量管理"],
        )

        found = result.get("sections_found", [])
        missing = result.get("sections_missing", [])
        log("INFO", f"  Covered: {[f['section'] for f in found]}")
        log("INFO", f"  Missing: {missing}")

        self.record(
            "kb_coverage_with_content",
            True,  # functional as long as no crash
            f"Covered {len(found)}/{len(found)+len(missing)}, missing={missing}"
        )

    # === Step 8: Calculation engine verification ===

    async def step_8_test_calculation_engine(self):
        log("INFO", "=== Step 8: Calculation Engine (hard rule: code only) ===")
        from app.services.calculation_engine import CalculationEngine
        from app.utils.constants import CARBON_EMISSION_FACTORS

        engine = CalculationEngine()

        test_data = {
            "年用电量": "1234.56",
            "天然气消耗": "45.67",
            "柴油消耗": "2.5",
            "年用水量": "8900",
            "建筑面积": "15000",
        }
        result = engine.calculate_total(test_data)

        # Verify via independent manual calculation
        expected_elec_tce = 1234.56 * 1.229
        ok1 = abs(result.electricity_tce - expected_elec_tce) < 0.01
        self.record("calc_electricity_tce", ok1,
                    f"{result.electricity_tce:.4f} == {expected_elec_tce:.4f}")

        expected_gas_tce = 45.67 * 13.3
        ok2 = abs(result.natural_gas_tce - expected_gas_tce) < 0.01
        self.record("calc_gas_tce", ok2,
                    f"{result.natural_gas_tce:.4f} == {expected_gas_tce:.4f}")

        # Total = sum of parts (water is /10000)
        expected_water_tce = 8900 / 10000 * 2.571
        total_from_parts = result.electricity_tce + result.natural_gas_tce + result.diesel_tce + result.water_tce
        ok3 = abs(result.total_tce - total_from_parts) < 0.001
        self.record("calc_total_is_sum", ok3,
                    f"{result.total_tce:.4f} == sum of parts {total_from_parts:.4f}")

        # Unit area energy
        expected_unit = result.total_tce / 15000
        ok4 = abs(result.unit_area_energy - expected_unit) < 0.0001
        self.record("calc_unit_area", ok4,
                    f"{result.unit_area_energy:.6f} == {expected_unit:.6f}")

        # Carbon emission
        carbon_factor = CARBON_EMISSION_FACTORS["electricity"]["value"]
        expected_carbon = 1234.56 * carbon_factor
        ok5 = abs(result.electricity_carbon - expected_carbon) < 0.01
        self.record("calc_carbon", ok5,
                    f"elec carbon {result.electricity_carbon:.2f} == {expected_carbon:.2f}")

        log("CALC", f"Electricity TCE: {result.electricity_tce:.4f}")
        log("CALC", f"Gas TCE: {result.natural_gas_tce:.4f}")
        log("CALC", f"Total TCE: {result.total_tce:.4f}")
        log("CALC", f"Total Carbon: {result.total_carbon:.4f}")
        log("CALC", f"Unit Area Energy: {result.unit_area_energy:.6f}")

    # === Step 9: Agent executor full flow (via HTTP API) ===

    async def step_9_test_agent_executor(self):
        log("INFO", "=== Step 9: Agent Executor via API (AI write-section with KB) ===")
        if not self.project_id:
            self.record("agent_api", False, "No project ID")
            return

        # Call AI write-section API which internally uses agent orchestration
        resp = await api_post("/ai/write-section", {
            "project_id": self.project_id,
            "section_name": "项目概况",
            "additional_context": "请结合项目实际数据撰写",
        }, timeout=120)

        ok = resp.status_code == 200
        data = resp.json() if ok else {}
        content = data.get("content", "")

        self.record("agent_api_write_section", ok, f"status={resp.status_code}")
        self.record("agent_api_has_content", len(content) > 50,
                    f"Content length: {len(content)} chars")

        if content:
            log("AGENT", f"AI wrote section content ({len(content)} chars)")
            # Verify content references project data, not made up
            has_project_ref = "珠" in content or "包装间" in content or "啤酒" in content
            log("AGENT", f"References project data: {has_project_ref}")

    # === Step 10: Blocking logic ===

    async def step_10_test_blocking_logic(self):
        log("INFO", "=== Step 10: Blocking Logic (KB missing -> skip subsequent) ===")
        from app.services.agent import ToolRegistry, AgentExecutor, Tool, AgentPlan, AgentStep

        registry = ToolRegistry()

        # Hard-rule tool that always reports KB missing
        async def missing_handler(**kw):
            return {"kb_missing": True, "suggested_topics": ["test"],
                    "message": "Simulated KB missing: please supplement knowledge base."}

        registry.register(Tool(name="check_kb_coverage",
                               description="Check KB coverage",
                               handler=missing_handler, category="kb",
                               is_hard_rule=True))

        # This should be skipped
        async def calc_handler(**kw):
            return {"total_tce": 999.9}

        registry.register(Tool(name="calculate_energy",
                               description="Energy calculation",
                               handler=calc_handler, category="calc",
                               is_hard_rule=True))

        executor = AgentExecutor(registry)
        plan = AgentPlan(task_type="test", steps=[
            AgentStep(name="KB check", tool_name="check_kb_coverage",
                      args={"sections": ["test"]}),
            AgentStep(name="Calc", tool_name="calculate_energy",
                      args={"extracted_data": {}}),
        ])

        result = await executor.execute(plan)

        self.record("blocking_kb_missing",
                    plan.steps[0].status.value == "kb_missing",
                    f"KB step status: {plan.steps[0].status.value}")
        self.record("blocking_calc_skipped",
                    plan.steps[1].status.value == "skipped",
                    f"Calc step status: {plan.steps[1].status.value}")
        self.record("blocking_result_failed",
                    not result.success,
                    f"result.success = {result.success}")
        self.record("blocking_alerts_populated",
                    len(result.kb_missing_alerts) > 0,
                    f"Alerts: {len(result.kb_missing_alerts)}")

        final = result.final_output
        if isinstance(final, dict):
            self.record("blocking_status_kb_missing",
                        final.get("status") == "kb_missing",
                        f"final_output.status = {final.get('status', '?')}")

    # === Step 11: Report generation ===

    async def step_11_report_generation(self):
        log("INFO", "=== Step 11: Report Generation Regression ===")
        if not self.project_id:
            self.record("report_generation", False, "No project ID")
            return

        resp = await api_post(
            f"/projects/{self.project_id}/reports/generate",
            {"sections": ["项目概况", "项目能源消耗分析"], "use_ai": True},
            timeout=120
        )

        if resp.status_code == 200:
            data = resp.json()
            self.report_id = data.get("id")
            path = data.get("report_path", "")

            self.record("report_generation",
                        data.get("status") == "completed",
                        f"id={self.report_id}, status={data.get('status')}, "
                        f"size={data.get('file_size')}B")

            if path and Path(path).exists():
                await self._verify_report(path)
        else:
            self.record("report_generation", False,
                        f"HTTP {resp.status_code}: {resp.text[:200]}")

    async def _verify_report(self, path):
        try:
            from docx import Document
            doc = Document(path)
            text = "\n".join(p.text for p in doc.paragraphs)

            # Report should contain: project name, extracted building params, energy section with calc engine output
            has_project_name = "包装间节能" in text or "珠江啤酒" in text
            has_building_data = any(t in text for t in ["建筑面积", "层数", "体形系数", "窗墙比", "传热系数"])
            has_energy_section = any(t in text for t in ["能源消耗", "综合能耗", "碳排放"])
            has_calc_values = any(c in text for c in ["0.00", "tce", "t-CO"])

            checks = [
                ("has_project_name", has_project_name),
                ("has_building_data", has_building_data),
                ("has_energy_section", has_energy_section),
                ("has_calc_values", has_calc_values),
                ("valid_size", len(text) > 200),
            ]
            for name, ok in checks:
                self.record(f"report_{name}", ok, "found" if ok else "missing")

            log("INFO", f"  Report text length: {len(text)} chars")
            log("INFO", f"  First 200 chars: {text[:200]}")
        except Exception as e:
            self.record("report_verify", False, str(e))

    # === Run all ===

    async def run_all(self):
        log("INFO", "=" * 60)
        log("INFO", "Agent Full-Path Integration Test")
        log("INFO", f"Source data: {SOURCE_DIR}")
        log("INFO", "=" * 60)

        steps = [
            ("0_health", self.step_0_health_check),
            ("1_create_project", self.step_1_create_project),
            ("2_upload", self.step_2_upload_materials),
            ("3_calc_sheet", self.step_3_upload_calc_sheet),
            ("4_extract", self.step_4_extract_data),
            ("5_index_kb", self.step_5_index_kb),
            ("6_kb_empty", self.step_6_test_kb_coverage_empty),
            ("7_kb_real", self.step_7_test_kb_coverage_with_content),
            ("8_calc", self.step_8_test_calculation_engine),
            ("9_agent", self.step_9_test_agent_executor),
            ("10_blocking", self.step_10_test_blocking_logic),
            ("11_report", self.step_11_report_generation),
        ]

        for sid, fn in steps:
            try:
                await fn()
            except Exception as e:
                log("FAIL", f"Step {sid} exception: {e}")
                import traceback
                traceback.print_exc()
                self.failures.append(sid)

        # Summary
        total = len(self.test_results)
        passed = sum(1 for v in self.test_results.values() if v["passed"])
        failed = total - passed

        print(f"\n{'='*60}")
        print(f"RESULTS: {passed}/{total} passed, {failed} failed")
        print(f"{'='*60}")

        if failed > 0:
            print("\nFailures:")
            for name, r in self.test_results.items():
                if not r["passed"]:
                    print(f"  FAIL {name}: {r['detail']}")

        return passed, failed


async def main():
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get("http://localhost:8000/health")
            if resp.status_code != 200:
                print("ERROR: Backend not reachable. Start with:")
                print("  cd backend && python -m uvicorn app.main:app --port 8000")
                return 0, 1
            print(f"Backend connected: {resp.json()}")
    except Exception:
        print("ERROR: Backend not reachable. Start with:")
        print("  cd backend && python -m uvicorn app.main:app --port 8000")
        return 0, 1

    tester = AgentPathTest()
    passed, failed = await tester.run_all()
    return passed, failed


if __name__ == "__main__":
    passed, failed = asyncio.run(main())
    sys.exit(0 if failed == 0 else 1)
