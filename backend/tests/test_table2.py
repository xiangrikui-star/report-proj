"""Test 表2 JSON+Vector storage and retrieval."""
import sys; sys.path.insert(0, '..')
import re, json
from pathlib import Path; import shutil
from app.services.knowledge_base import general_kb

# clean rebuild
kb_dir = general_kb.persist_dir
if kb_dir.exists(): shutil.rmtree(str(kb_dir)); kb_dir.mkdir(parents=True,exist_ok=True)
general_kb._vectorstore = None; general_kb._bm25 = None; general_kb._bm25_loaded = False

fpath = Path(r'd:/mytest/节能报告系统-2/资料/电力变压器能效限定值及能效等级/GB20052-2024_表2_10kV干式配电变压器.md')
text = fpath.read_text(encoding='utf-8')
n = general_kb.index_text(text, source_name='表2_干式')
general_kb._ensure_bm25()

# extract JSON
m = re.search(r'```json\s*\n(.*?)\n```', text, re.DOTALL)
jd = json.loads(m.group(1)) if m else {}
tbl = jd.get('容量表', {})

print(f'=== Storage ===')
print(f'Vector chunks: {n} (only facts, JSON excluded)')
print(f'BM25 content: {general_kb._bm25._metas[0]["content"][:150]}')
print(f'JSON capacities: {len(tbl)}')
print(f'JSON top-level keys: {list(jd.keys())}')
print()

print(f'=== JSON direct lookup (100% accurate) ===')
for cap in ['2000kVA','30kVA','2500kVA','630kVA','800kVA']:
    entry = tbl[cap]
    if '方案一' in entry:
        e1 = entry['方案一']['1级']['电工钢带']
        e2 = entry['方案二']['1级']['电工钢带']
        print(f'  {cap} 方案一: 空载={e1["空载损耗"]}W  B级负载={e1["负载损耗"]["B"]}W')
        print(f'  {cap} 方案二: 空载={e2["空载损耗"]}W  B级负载={e2["负载损耗"]["B"]}W')
    else:
        e = entry['1级']['电工钢带']
        print(f'  {cap}: 空载={e["空载损耗"]}W  B级负载={e["负载损耗"]["B"]}W')
print()

print(f'=== JSON edge cases ===')
# H级 insulation
e = tbl['2000kVA']['1级']['非晶合金']
print(f'  2000kVA 1级非晶 H级负载={e["负载损耗"]["H"]}W')
# 3级 (energy efficiency limit)
e3 = tbl['1000kVA']['3级']['电工钢带']
print(f'  1000kVA 3级电工钢 空载={e3["空载损耗"]}W (能效限定值)')
# 绝缘等级 metadata
print(f'  绝缘等级: {jd.get("绝缘等级", {})}')
print(f'  短路阻抗分段: {jd.get("短路阻抗分段", {})}')
print()

print(f'=== Vector concept search ===')
for q in ['绝缘等级温度对应关系','短路阻抗分段规则','630kVA两组标准数据','干式变压器能效等级划分','非晶合金空载损耗']:
    docs = general_kb.search(q, top_k=1)
    c = docs[0].get('content','')[:150]
    print(f'  Q: {q}')
    print(f'  A: {c[:130]}')
    print()
