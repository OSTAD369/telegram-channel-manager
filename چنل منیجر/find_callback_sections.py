import sys, re

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()

funcs = re.findall(r'async def (_handle_callback_section_\d+)\([^)]+\)[^:]*:\s*"""([^"]+)"""', c4)
print(f'Found {len(funcs)} callback sections:')
for name, doc in funcs:
    print(f'{name}: {doc.strip()}')
