"""Test 表4-表7 JSON+Vector storage and retrieval."""
import sys; sys.path.insert(0, '..')
import re, json
from pathlib import Path; import shutil
from app.services.knowledge_base import general_kb

# clean rebuild
kb_dir = general_kb.persist_dir
if kb_dir.exists(): shutil.rmtree(str(kb_dir)); kb_dir.mkdir(parents=True,exist_ok=True)
general_kb._vectorstore = None; general_kb._bm25 = None; general_kb._bm25_loaded = False

files = [
    'GB20052-2024_表4_35kV油浸式有载调压电力变压器.md',
    'GB20052-2024_表5_66kV油浸式无励磁调压电力变压器.md',
    'GB20052-2024_表6_66kV油浸式有载调压电力变压器.md',
    'GB20052-2024_表7_110kV油浸式无励磁调压电力变压器.md',
]
base = Path(r'd:/mytest/节能报告系统-2/资料/电力变压器能效限定值及能效等级')

all_json = []
for f in files:
    fpath = base / f
    text = fpath.read_text(encoding='utf-8')
    n = general_kb.index_text(text, source_name=f.split('_')[-1].replace('.md',''))
    m = re.search(r'```json\s*\n(.*?)\n```', text, re.DOTALL)
    if m:
        jd = json.loads(m.group(1))
        caps = len(jd.get('容量表', {}))
        all_json.append((jd['table_id'], jd['voltage_level'], jd['transformer_type'], caps, jd))
    print(f'  {f[:50]}: vec={n}chunks json={caps}caps')

general_kb._ensure_bm25()
print(f'Total: {general_kb.vectorstore._collection.count()} vector chunks')
print()

# Test each table's JSON
for tid, v, tt, n, jd in all_json:
    tbl = jd['容量表']
    # pick first, middle, last capacity
    keys = sorted(tbl.keys(), key=lambda x: int(re.findall(r'\d+', x)[0]))
    caps = [keys[0], keys[len(keys)//2], keys[-1]]
    print(f'=== {tid} {v} {tt} ({n} caps) ===')
    for cap in caps:
        e = tbl[cap]
        e1 = e['1级']
        print(f'  {cap}: 空载={e1["空载损耗"]}kW 负载={e1.get("负载损耗","?")}kW  Z={e["短路阻抗"]}')
    # show unique metadata
    for k in jd:
        if k not in ('standard_id','table_id','voltage_level','transformer_type','winding','tap_changer','application','容量表'):
            print(f'  [{k}]: {jd[k]}')
    print()

# Vector search across all 4 tables
print('=== Vector concept search (cross-table) ===')
for q in ['35kV有载调压','66kV无励磁调压','110kV电力变压器','有载和无励磁调压区别']:
    docs = general_kb.search(q, top_k=1)
    c = docs[0].get('content','')[:180]
    src = docs[0].get('source','?')
    print(f'  Q: {q}')
    print(f'  A(src={src}): {c[:130]}')
    print()
