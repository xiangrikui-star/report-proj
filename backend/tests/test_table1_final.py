import sys; sys.path.insert(0, '..')
import re, json
from pathlib import Path; import shutil
from app.services.knowledge_base import general_kb

kb_dir = general_kb.persist_dir
if kb_dir.exists(): shutil.rmtree(str(kb_dir)); kb_dir.mkdir(parents=True,exist_ok=True)
general_kb._vectorstore = None; general_kb._bm25 = None; general_kb._bm25_loaded = False

fpath = Path(r'd:/mytest/节能报告系统-2/资料/电力变压器能效限定值及能效等级/GB20052-2024_表1_10kV油浸式配电变压器.md')
text = fpath.read_text(encoding='utf-8')
n = general_kb.index_text(text, source_name='表1_油浸式')
general_kb._ensure_bm25()

m = re.search(r'```json\s*\n(.*?)\n```', text, re.DOTALL)
jd = json.loads(m.group(1)) if m else {}
tbl = jd.get('容量表', {})

print(f'Vector chunks: {n}  JSON: {len(tbl)} capacities')
print(f'Facts: {general_kb._bm25._metas[0]["content"][:150]}')
print()

print('=== JSON exact lookup (100% accurate) ===')
for cap in ['2000kVA','30kVA','50kVA','1600kVA','2500kVA','630kVA']:
    e = tbl[cap]
    ee = e['1级']['电工钢带']
    dyn = ee['负载损耗']['Dyn11']
    yyn0 = ee['负载损耗'].get('Yyn0', 'N/A') if e.get('有Yyn0') else '(630+无Yyn0)'
    print(f'  {cap}: 空载={ee["空载损耗"]}W Dyn11={dyn}W Yyn0={yyn0}  Z={e["短路阻抗"]}')
print()

print('=== Vector concept search ===')
for q in ['能效等级含义','短路阻抗分段','Dyn11和Yyn0区别','非晶比例','630kVA以上规则']:
    docs = general_kb.search(q, top_k=1)
    print(f'  Q: {q}')
    print(f'  A: {docs[0].get("content","")[:130]}')
    print()
