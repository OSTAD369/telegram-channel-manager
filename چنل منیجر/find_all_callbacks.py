import sys, re

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()

cb_patterns = set(re.findall(r'callback_data=["\']([^"\']+)["\']', c4))
btn_patterns = set(re.findall(r'btn\([^,]+,\s*["\']([^"\']+)["\']', c4))
data_starts = set(re.findall(r'data\.startswith\(["\']([^"\']+)["\']', c4))
data_equals = set(re.findall(r'data\s*==\s*["\']([^"\']+)["\']', c4))

all_cb = cb_patterns | btn_patterns | data_starts | data_equals

prefixes = {}
for p in all_cb:
    parts = p.split(':')
    pfx = parts[0]
    act = parts[1] if len(parts) > 1 else "_exact"
    prefixes.setdefault(pfx, set()).add(act)

print(f"Total distinct callback patterns: {len(all_cb)}")
print(f"Total prefixes: {len(prefixes)}")
for pfx in sorted(prefixes.keys()):
    print(f"  {pfx}: {sorted(list(prefixes[pfx]))[:12]}")
