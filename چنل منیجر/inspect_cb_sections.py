import sys, re

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()

# Let's see the start line of _handle_callback_section_2 and end of _handle_callback_section_21
lines = c4.splitlines()
start_s2 = None
end_s21 = None
for i, l in enumerate(lines):
    if 'async def _handle_callback_section_2(' in l:
        start_s2 = i
    if 'async def callback_router(' in l:
        end_s21 = i
        break

print(f"Callback sections 2..21 start at line {start_s2+1} and end at line {end_s21}")
