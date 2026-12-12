import sys, ast

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

for i in range(5615, min(len(lines), 6600)):
    l = lines[i]
    if l.startswith('async def ') or l.startswith('def '):
        print(f"Line {i+1}: {l.strip()[:60]}")
