import sys, re

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

print('Total lines in v4:', len(lines))

sections = []
for i, l in enumerate(lines):
    if l.strip().startswith('#') and ('===' in l or '---' in l or 'بخش' in l or 'SECTION' in l.upper()):
        sections.append((i+1, l.strip()[:80]))

print(f'Found {len(sections)} sections:')
for s in sections[:30]:
    print(f'Line {s[0]}: {s[1]}')
