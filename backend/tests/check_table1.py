import re
text = open(r'd:/mytest/节能报告系统-2/资料/电力变压器能效限定值及能效等级/GB20052-2024_表1_10kV油浸式配电变压器.md', encoding='utf-8').read()
m = re.search(r'```json\s*\n(.*?)\n```', text, re.DOTALL)
print(f'JSON block found: {bool(m)}')
if m:
    print(f'JSON length: {len(m.group(1))} chars')
    print(f'First 100: {m.group(1)[:100]}')
    print(f'Last 100: {m.group(1)[-100:]}')
else:
    idx = text.find('```json')
    print(f'First ```json at position: {idx}')
    if idx >= 0:
        snippet = text[idx:idx+200]
        print(f'Snippet: {repr(snippet)}')
