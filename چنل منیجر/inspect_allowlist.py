import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v3_1_1_baseline.py', 'r', encoding='utf-8') as f:
    c3 = f.read()

lines = c3.splitlines()
allowlist_lines = []
in_allowlist = False
for l in lines:
    if 'CALLBACK_ACTION_ALLOWLIST' in l:
        in_allowlist = True
    if in_allowlist:
        allowlist_lines.append(l)
        if l.strip().endswith('}'):
            break

print('CALLBACK_ACTION_ALLOWLIST in v3.1.1:')
print('\n'.join(allowlist_lines))
