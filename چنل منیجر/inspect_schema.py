import sys, re

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()
with open('Telegram_Channel_Manager_Pro_v3_1_1_baseline.py', 'r', encoding='utf-8') as f:
    c3 = f.read()

def get_tables(code):
    return re.findall(r'CREATE TABLE IF NOT EXISTS\s+([a-zA-Z0-9_]+)', code, re.IGNORECASE)

t4 = set(get_tables(c4))
t3 = set(get_tables(c3))

print('Tables in v4:', len(t4), sorted(list(t4)))
print('Tables in v3:', len(t3), sorted(list(t3)))
print('Diff v4 - v3:', sorted(list(t4 - t3)))
print('Diff v3 - v4:', sorted(list(t3 - t4)))

v4_ver = re.findall(r'"db_schema_version":\s*"([^"]+)"', c4)
v3_ver = re.findall(r'"db_schema_version":\s*"([^"]+)"', c3)
print('v4 schema version:', v4_ver)
print('v3 schema version:', v3_ver)

# Inspect migration statements
def get_alter_statements(code):
    return [line.strip() for line in code.splitlines() if 'ALTER TABLE' in line]

print('\nv4 ALTER TABLE count:', len(get_alter_statements(c4)))
for s in get_alter_statements(c4):
    print('  v4 alter:', s)

print('\nv3 ALTER TABLE count:', len(get_alter_statements(c3)))
for s in get_alter_statements(c3):
    print('  v3 alter:', s)
