import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

print(f"Total lines in baseline: {len(lines)}")

# Let's see where callback_router is located
for i, l in enumerate(lines):
    if 'async def callback_router' in l:
        print(f"callback_router starts at line {i+1}")
    if 'def main()' in l:
        print(f"main() starts at line {i+1}")
    if 'def run_selftests' in l or 'async def run_selftests' in l:
        print(f"run_selftests starts at line {i+1}")
