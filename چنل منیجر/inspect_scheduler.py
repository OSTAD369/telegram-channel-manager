import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()

def extract_func(code, name):
    lines = code.splitlines()
    res = []
    in_f = False
    for l in lines:
        if l.startswith(f"def {name}") or l.startswith(f"async def {name}"):
            in_f = True
        if in_f:
            res.append(l)
            if len(res) > 1 and l.strip() and not l.startswith(' ') and not l.startswith('\t'):
                break
    return '\n'.join(res)

print("=== scheduler_worker_loop ===")
print(extract_func(c4, 'scheduler_worker_loop')[:2000])

print("\n=== execute_multi_channel_publish ===")
print(extract_func(c4, 'execute_multi_channel_publish')[:2000])
