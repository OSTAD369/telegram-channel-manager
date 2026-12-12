import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('src_parts/state_machine_and_commands.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

for i, l in enumerate(lines):
    if 'return False' in l and i < 600:
        print(f"return False at line {i+1}: {l.strip()}")
    if 'async def cmd_start(' in l:
        print(f"cmd_start at line {i+1}")
        break
