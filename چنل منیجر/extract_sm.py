import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()

lines = c4.splitlines()

sm_idx = None
test_idx = None
for i, l in enumerate(lines):
    if 'async def _handle_message_state_machine(' in l:
        sm_idx = i
    if 'async def run_selftests(' in l or 'def run_selftest(' in l:
        test_idx = i
        break

print(f"State machine and commands start at {sm_idx+1} and end at {test_idx+1}")
sm_lines = lines[sm_idx:test_idx]
print(f"Total lines: {len(sm_lines)}")

# Save to src_parts/state_machine_and_commands.py
with open('src_parts/state_machine_and_commands.py', 'w', encoding='utf-8') as f:
    f.write('\n'.join(sm_lines))
print("Saved to src_parts/state_machine_and_commands.py")
