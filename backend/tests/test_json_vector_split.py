"""Test JSON+Vector split architecture."""
import sys; sys.path.insert(0, '..')
from pathlib import Path; import shutil, json, re
from app.services.knowledge_base import general_kb

# Clean rebuild
kb_dir = general_kb.persist_dir
if kb_dir.exists(): shutil.rmtree(str(kb_dir)); kb_dir.mkdir(parents=True,exist_ok=True)
general_kb._vectorstore = None; general_kb._bm25 = None; general_kb._bm25_loaded = False

fpath = Path(r'd:/mytest/节能报告系统-2/资料/电力变压器能效限定值及能效等级/GB20052-2024_表1_10kV油浸式配电变压器.md')
text = fpath.read_text(encoding='utf-8')
n = general_kb.index_text(text, source_name='表1')
general_kb._ensure_bm25()

# Extract JSON block
m = re.search(r'```json\s*\n(.*?)\n```', text, re.DOTALL)
json_data = json.loads(m.group(1)) if m else {}
tbl = json_data.get('容量表', {})

print(f'=== Storage ===')
print(f'Vector chunks: {n} (事实清单 only, JSON excluded)')
print(f'JSON capacities: {len(tbl)} (30kVA~2500kVA)')
print(f'First BM25 chunk: {general_kb._bm25._metas[0]["content"][:120]}')
print()

print(f'=== JSON direct lookup (100% accurate, O(1)) ===')
for cap in ['2000kVA','30kVA','50kVA','1600kVA','2500kVA']:
    e = tbl[cap]['1级']['电工钢带']
    print(f'  {cap}: 空载={e["空载损耗"]}W  Dyn11={e["负载损耗"]["Dyn11"]}W')

print()
print(f'=== Vector search (facts/concepts only) ===')
for q in ['能效等级含义','短路阻抗分段','Dyn11和Yyn0区别','非晶比例']:
    docs = general_kb.search(q, top_k=1)
    print(f'  Q: {q}')
    print(f'  A: {docs[0].get("content","")[:150]}')
    print()
