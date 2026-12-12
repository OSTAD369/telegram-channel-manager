import sys, re

sys.stdout.reconfigure(encoding='utf-8')

with open('Telegram_Channel_Manager_Pro_v4_0_0_baseline.py', 'r', encoding='utf-8') as f:
    c4 = f.read()

lines = c4.splitlines()

s2_idx = None
router_idx = None
for i, l in enumerate(lines):
    if 'async def _handle_callback_section_2(' in l:
        s2_idx = i
    if 'async def callback_router(' in l:
        router_idx = i
        break

sec_lines = lines[s2_idx:router_idx]
sec_text = '\n'.join(sec_lines)

if "JOIN channel_memberships cm ON cm.channel_id=c.id" in sec_text:
    print("Found flawed join in section 11!")
    sec_text = re.sub(
        r'SELECT c\.id, c\.title FROM channels c\s+JOIN channel_memberships cm ON cm\.channel_id=c\.id\s+WHERE cm\.user_id=\? AND cm\.is_active=1 AND c\.is_active=1\s+""",\s*\(uid,\)\)\.fetchall\(\)',
        '''SELECT DISTINCT c.id, c.title FROM channels c
                    LEFT JOIN channel_memberships cm
                      ON cm.channel_id=c.id AND cm.user_id=? AND cm.is_active=1
                     AND cm.role IN ('admin','reviewer','writer')
                    WHERE c.is_active=1 AND (c.owner_id=? OR cm.user_id=?)
                    ORDER BY c.title COLLATE NOCASE
                """, (uid, uid, uid)).fetchall()''',
        sec_text
    )
    print("Replaced successfully with regex!")

print("Total extracted lines for sections 2..21:", len(sec_text.splitlines()))
with open('src_parts/sections_2_to_21_extracted.py', 'w', encoding='utf-8') as f:
    f.write(sec_text)
print("Saved to src_parts/sections_2_to_21_extracted.py")
