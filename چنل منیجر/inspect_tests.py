import sys

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()
with open('Telegram_Channel_Manager_Pro_v3_1_1_baseline.py', 'r', encoding='utf-8') as f:
    c3 = f.read()

def find_tests(code):
    lines = code.splitlines()
    in_test = False
    tests = []
    for l in lines:
        if 'def run_selftest' in l:
            in_test = True
        if in_test and (l.startswith('def test_') or l.startswith('async def test_') or 'assert' in l):
            tests.append(l.strip())
        if in_test and l.startswith('if __name__'):
            break
    return tests

t4 = find_tests(c4)
t3 = find_tests(c3)

print('v4 tests count/lines:', len(t4))
for t in t4[:15]:
    print('  v4 test:', t)

print('\nv3 tests count/lines:', len(t3))
for t in t3[:15]:
    print('  v3 test:', t)
