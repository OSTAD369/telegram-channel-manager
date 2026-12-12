import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()

lines = c4.splitlines()
router_lines = []
in_router = False
for l in lines:
    if 'async def callback_router' in l:
        in_router = True
    if in_router:
        router_lines.append(l)
        if l.startswith('async def ') and 'callback_router' not in l:
            break
        if l.startswith('def ') and 'callback_router' not in l:
            break

print('Router lines count:', len(router_lines))
print('\n'.join(router_lines[:40]))
