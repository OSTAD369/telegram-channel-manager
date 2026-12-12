import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()
with open('Telegram_Channel_Manager_Pro_v3_1_1_baseline.py', 'r', encoding='utf-8') as f:
    c3 = f.read()

def get_sec11(code):
    lines = code.splitlines()
    in_s = False
    res = []
    for l in lines:
        if 'async def _handle_callback_section_11(' in l:
            in_s = True
        if in_s:
            res.append(l)
            if 'async def _handle_callback_section_12(' in l:
                break
    return '\n'.join(res[:-1])

s11_4 = get_sec11(c4)
s11_3 = get_sec11(c3)

print("=== s11 in v4 (lines):", len(s11_4.splitlines()))
print("=== s11 in v3 (lines):", len(s11_3.splitlines()))

# Let's inspect the all_chans query in both
for l in s11_4.splitlines():
    if 'SELECT' in l or 'JOIN' in l or 'WHERE' in l:
        print("v4:", l)

for l in s11_3.splitlines():
    if 'SELECT' in l or 'JOIN' in l or 'WHERE' in l:
        print("v3:", l)
