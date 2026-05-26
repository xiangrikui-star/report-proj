"""Fix 表1 file to JSON+Vector format."""
import re, json

old = open(r'd:/mytest/节能报告系统-2/资料/电力变压器能效限定值及能效等级/GB20052-2024_表1_10kV油浸式配电变压器_old.md', encoding='utf-8').read()

# Extract facts
facts = []
for line in old.split('\n'):
    if line.startswith('---') and len(line.strip()) < 10:
        break
    if line.strip():
        facts.append(line)

# Extract numerical data
caps = {}
current_cap = None
for line in old.split('\n'):
    m = re.match(r'### 10kV油浸式配电变压器(\d+kVA)', line)
    if m:
        current_cap = m.group(1)
        caps[current_cap] = {'1级': {}, '2级': {}, '3级': {}}
    if current_cap and '空载损耗' in line:
        for mat in ['电工钢带', '非晶合金']:
            for lv in ['1级', '2级', '3级']:
                if mat in line and lv in line:
                    has_yyn0 = 'Yyn0' in line
                    m2 = re.match(r'.*?(\d+kVA) (\d)级' + mat + r'空载损耗(\d+)W.*?Dyn11负载损耗(\d+)W' + (r'.*?Yyn0负载损耗(\d+)W' if has_yyn0 else ''), line)
                    if m2:
                        ld = {'Dyn11': int(m2.group(4))}
                        if has_yyn0:
                            ld['Yyn0'] = int(m2.group(5))
                        caps[current_cap][lv][mat] = {'空载损耗': int(m2.group(3)), '负载损耗': ld}

# Add impedance and Yyn0 rules
for cap in caps:
    cap_num = int(re.findall(r'\d+', cap)[0])
    if cap_num <= 500:
        caps[cap]['短路阻抗'] = '4.0%'
        caps[cap]['有Yyn0'] = True
    elif cap_num <= 1250:
        caps[cap]['短路阻抗'] = '4.5%'
        caps[cap]['有Yyn0'] = False
    else:
        caps[cap]['短路阻抗'] = '5.0%'
        caps[cap]['有Yyn0'] = False

jd = {
    'standard_id': 'GB 20052-2024',
    'table_id': '表1',
    'voltage_level': '10kV',
    'transformer_type': '油浸式',
    'winding': '三相双绕组',
    'tap_changer': '无励磁调压',
    'application': '配电变压器',
    '短路阻抗分段': {'30-500kVA': '4.0%', '630-1250kVA': '4.5%', '1600-2500kVA': '5.0%'},
    'Yyn0规则': '630kVA及以上不区分Yyn0联结组',
    '非晶比例': '非晶合金空载损耗约为电工钢带的30%至50%',
    '容量表': caps,
}

# Build new file
lines = []
lines.append('# 10kV油浸式配电变压器能效等级（表1）')
lines.append('')
lines.extend(facts)
lines.append('')
lines.append('## JSON数据表')
lines.append('')
lines.append('```json')
lines.append(json.dumps(jd, ensure_ascii=False, indent=2))
lines.append('```')
lines.append('')

new = '\n'.join(lines)
outpath = r'd:/mytest/节能报告系统-2/资料/电力变压器能效限定值及能效等级/GB20052-2024_表1_10kV油浸式配电变压器.md'
with open(outpath, 'w', encoding='utf-8') as f:
    f.write(new)

print(f'Written: {len(new)} chars, {len(caps)} capacities')
print(f'Has ```json: {"```json" in new}')
