"""Checks on the packaged project that need neither Blender nor an API key. Standard library only."""
import json
import re
import sys
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent; SKILL = ROOT / 'skills/blender-character-decision-loop'; STUDIO = SKILL / 'assets/project/studio'; bad = []
def check(ok, what):
    if not ok: bad.append(what)

text = [p for p in ROOT.rglob('*') if p.is_file() and '.git' not in p.relative_to(ROOT).parts and p.suffix in {'.py', '.js', '.sh', '.md', '.json', '.txt'}]
for p in text:
    raw = p.read_bytes(); name = p.relative_to(ROOT).as_posix(); s = raw.decode('utf8')
    if p.suffix == '.py': compile(s, name, 'exec')
    if p.suffix == '.json': json.loads(s)
    if p.suffix == '.sh': check(b'\r' not in raw, name + ': CRLF')
    check(not re.search('AI' + r'za[0-9A-Za-z_-]{30}|C:[\\/]+Users[\\/]+\w+', s), name + ': key or personal path')
skill = (SKILL / 'SKILL.md').read_text(encoding='utf8')
check('name: ' + SKILL.name in skill, 'skill name differs from its folder'); check(len(skill.splitlines()) < 300, 'SKILL.md is too long')
for link in re.findall(r'\]\((references/[^)#]+)', skill): check((SKILL / link).exists(), 'missing ' + link)
for name in set(re.findall(r'\b([a-z_]+\.(?:py|js|sh))\b', skill)): check((STUDIO / name).exists() or (SKILL / 'scripts' / name).exists() or (STUDIO.parent / 'src' / name).exists(), 'SKILL.md names a missing file: ' + name)
for subject in ('', 'body'):
    p = json.loads((STUDIO / subject / 'params.json').read_text(encoding='utf8')); check(all(re.fullmatch('#[0-9A-Fa-f]{6}', c) for c in p['color'].values()), subject + ' colours')
p = json.loads((STUDIO / 'body/params.json').read_text(encoding='utf8')); details = json.loads((STUDIO / 'body/questions.json').read_text(encoding='utf8'))['details']
check(set(p['parts']) == set(details), 'close-up parts and questions differ')
for name in ('torso', 'leg', 'foot'):
    rows = p['base'][name]
    check(all(len(row) == 5 and min(row[3:]) > 0 for row in rows), name + ' invalid cross-section')
    check(all(a[1] < b[1] for a, b in zip(rows, rows[1:])), name + ' non-increasing height rows')
view = json.loads((STUDIO / 'body/view.json').read_text(encoding='utf8'))
check(p['base']['foot'][-1][1] < view['floor'], 'foot extends through sole')
check(skill.index('--stage base') < skill.index('bash round.sh 01', skill.index('## B.')), 'base must precede outfit')
check(p['arm']['hand_mode'] == 'auto' and p['arm']['nails'], 'hand defaults')
check(not (STUDIO / '_hand_anatomy.py').exists(), 'do not package the local hand module')
for script in ('auto_motion.py','motion_rig.py','hem_motion.py','window_frames.py','check_skin.py'):
    check((STUDIO / script).is_file(), 'missing motion automation: ' + script)
check('auto_motion.py' in skill, 'missing default motion entry point')
check((STUDIO / 'audit_blend.py').exists(), 'missing audit_blend.py')
check((STUDIO / 'split_head_sheet.py').exists(), 'missing split_head_sheet.py')
check((STUDIO / 'crop_head_orbit.py').exists(), 'missing crop_head_orbit.py')
check((SKILL / 'references/craft-diagnostics.md').exists(), 'missing references/craft-diagnostics.md')
with tempfile.TemporaryDirectory() as td:
    folder = Path(td)
    cmd = [sys.executable, SKILL / 'scripts/new_project.py', folder/'out', '--no-venv', '--hand-skill', folder/'local']
    for reason in ('Expected scripts/anatomy.py', 'Unverified hand module'):
        result = subprocess.run(cmd, capture_output=True, text=True, errors='replace')
        check(result.returncode and reason in result.stderr and not (folder/'out').exists(), reason)
        if not (folder/'local').exists():
            (folder/'local/scripts').mkdir(parents=True)
            (folder/'local/scripts/anatomy.py').write_text('raise AssertionError()', encoding='utf8')
print('\n'.join(bad) or f'ok: {len(text)} files'); sys.exit(bool(bad))
