"""Check documentation links and verification ledger integrity, not robot behavior."""
import csv
import re
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
errors = []
for path in ROOT.rglob('*.md'):
    for target in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
        if '://' in target or target.startswith(('#', 'mailto:')):
            continue
        local = target.split('#', 1)[0]
        if local and not (path.parent / local).exists():
            errors.append(f'{path.relative_to(ROOT)}: missing {local}')
with (ROOT / 'tests/verification.csv').open(newline='', encoding='utf-8') as f:
    rows = list(csv.DictReader(f))
ids = [row['id'] for row in rows]
if len(set(ids)) != len(ids):
    errors.append('Duplicate test IDs')
for row in rows:
    if row['status'] not in {'NOT TESTED', 'PASS', 'FAIL', 'BLOCKED', 'NOT IMPLEMENTED'}:
        errors.append(f"Invalid status: {row['id']}")
    if row['status'] in {'PASS', 'FAIL'} and not all(row[k].strip() for k in ('observed_result','evidence','tester','date')):
        errors.append(f"Missing execution evidence: {row['id']}")
if errors:
    raise SystemExit('\n'.join(errors))
print(f'Documentation integrity OK; {len(rows)} verification cases. No hardware tests executed.')
