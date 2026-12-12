import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('src_parts/state_machine_and_commands.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

for i, l in enumerate(lines[-60:]):
    print(f"{len(lines)-60+i+1}: {l.rstrip()}")
