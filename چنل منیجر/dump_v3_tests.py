import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v3_1_1_baseline.py', 'r', encoding='utf-8') as f:
    c3 = f.read()

# Extract run_selftest
lines = c3.splitlines()
start = False
test_lines = []
for l in lines:
    if 'def run_selftest' in l:
        start = True
    if start:
        test_lines.append(l)

print('v3.1.1 test count lines:', len(test_lines))
with open('v3_tests_extracted.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(test_lines))
print('Saved v3 tests to v3_tests_extracted.txt')
