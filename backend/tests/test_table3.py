import sys; sys.path.insert(0, '..')
import re, json
from pathlib import Path; import shutil
from app.services.knowledge_base import general_kb

kb_dir = general_kb.persist_dir
if kb_dir.exists(): shutil.rmtree(str(kb_dir)); kb_dir.mkdir(parents=True,exist_ok=True)
general_kb._vectorstore = None; general_kb._bm25 = None; general_kb._bm25_loaded = False

fpath = Path(r'd:/mytest/节能报告系统-2/资料/电力变压器能效限定值及能效等级/GB20052-2024_表3_35kV油浸式无励磁调压电力变压器.md')
text = fpath.read_text(encoding='utf-8')
n = general_kb.index_text(text, source_name='表3_35kV')
general_kb._ensure_bm25()

m = re.search(r'```json\s*\n(.*?)\n```', text, re.DOTALL)
jd = json.loads(m.group(1)) if m else {}
tbl = jd.get('容量表', {})

print(f'Vector chunks: {n}  JSON: {len(tbl)} capacities')
print(f'Facts preview: {general_kb._bm25._metas[0]["content"][:180]}')
print()

print('=== JSON exact lookup ===')
for cap in ['3150kVA','10000kVA','20000kVA','31500kVA']:
    e = tbl[cap]
    print(f'  {cap}(Z={e["短路阻抗"]}):')
    print(f'    1级: 空载={e["1级"]["空载损耗"]}kW  负载={e["1级"]["负载损耗"]}kW')
    print(f'    2级: 空载={e["2级"]["空载损耗"]}kW  负载={e["2级"]["负载损耗"]}kW  (负载同1级!)')
    print(f'    3级: 空载={e["3级"]["空载损耗"]}kW  负载={e["3级"]["负载损耗"]}kW')
print()

print('=== JSON edge cases ===')
print(f'  短路阻抗分段: {jd.get("短路阻抗分段", {})}')
print(f'  损耗规则: {jd.get("损耗规则", "")}')
print(f'  参考温度: {jd.get("reference_temperature", "")}')
print()

print('=== Vector concept search ===')
for q in ['35kV变压器能效等级','短路阻抗分段规则','1级和2级负载损耗区别','参考温度']:
    docs = general_kb.search(q, top_k=1)
    c = docs[0].get('content','')[:150]
    print(f'  Q: {q}')
    print(f'  A: {c[:130]}')
    print()
