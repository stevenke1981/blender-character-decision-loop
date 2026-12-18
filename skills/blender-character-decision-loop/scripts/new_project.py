"""python new_project.py DEST [--ffmpeg PATH] [--no-venv]   Create a working copy of the character-modelling project.

Copies assets/project to DEST, makes a Python environment in DEST/studio/.venv and reports missing tools.
Never overwrites: DEST must be missing or empty. Exit codes: 0 ready, 1 refused or failed, 3 created but a tool or key is missing.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument('dest', type=Path); ap.add_argument('--ffmpeg', type=Path); ap.add_argument('--no-venv', action='store_true')
ap.add_argument('--hand-skill', type=Path, help='Local blender-hand-modeling v2.2 skill directory')
a = ap.parse_args()
source = Path(__file__).resolve().parent.parent / 'assets/project'
if not source.is_dir(): sys.exit(f'Template missing: {source}. Reinstall the skill.')
if a.dest.exists() and (not a.dest.is_dir() or any(a.dest.iterdir())): sys.exit(f'Refusing: {a.dest} exists and is not empty.')
if a.ffmpeg and not a.ffmpeg.is_file(): sys.exit(f'No such file: {a.ffmpeg}')
sys.path.insert(0, str(source / 'studio'))
from hand_model import verified
companion = a.hand_skill or Path(__file__).resolve().parents[2] / 'blender-hand-modeling'
hand = companion / 'scripts' / 'anatomy.py'
if a.hand_skill and not hand.is_file():
    ap.error('Expected scripts/anatomy.py under --hand-skill')
module_text = verified(hand) if hand.is_file() else None
shutil.copytree(source, a.dest, dirs_exist_ok=True,
                ignore=shutil.ignore_patterns('__pycache__', '_hand_anatomy.py'))
work = a.dest / 'studio'
if module_text:
    (work / '_hand_anatomy.py').write_bytes(module_text.encode())
    print('HANDS anatomical, local module verified')
else:
    print('HANDS legacy only. Install the companion or supply --hand-skill for articulated fingers.')
if a.ffmpeg: (work / 'ffmpeg.txt').write_text(a.ffmpeg.resolve().as_posix() + '\n', encoding='utf8')
if not a.no_venv:
    venv = work / '.venv'; uv = shutil.which('uv')
    python = venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python'); need = ['-r', str(work / 'requirements.txt')]
    steps = [[uv, 'venv', '-q', str(venv)], [uv, 'pip', 'install', '-q', '--python', str(python), *need]] if uv else \
            [[sys.executable, '-m', 'venv', str(venv)], [str(python), '-m', 'pip', 'install', '-q', *need]]
    for step in steps:
        if subprocess.run(step).returncode: sys.exit('Failed: ' + ' '.join(step))
missing = [t for t in ('blender', 'node', 'bash') if not shutil.which(t)]
if not (a.ffmpeg or os.environ.get('FFMPEG') or shutil.which('ffmpeg')): missing.append('ffmpeg (rerun with --ffmpeg PATH, or write its path to studio/ffmpeg.txt)')
if not (os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY')): missing.append('GEMINI_API_KEY or GOOGLE_API_KEY in the environment')
print('Created', work)
for m in missing: print('MISSING', m)
sys.exit(3 if missing else 0)
