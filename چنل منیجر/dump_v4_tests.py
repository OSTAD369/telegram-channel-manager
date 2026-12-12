import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()

lines = c4.splitlines()
start = False
test_lines = []
for l in lines:
    if 'def run_selftests' in l:
        start = True
    if start:
        test_lines.append(l)

print('v4 test count lines:', len(test_lines))
with open('v4_tests_extracted.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(test_lines))
print('Saved v4 tests to v4_tests_extracted.txt')
