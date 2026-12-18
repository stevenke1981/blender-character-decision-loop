"""python install.py SKILLS_DIR   Copy the skill into a skills folder, such as ~/.claude/skills or ~/.agents/skills.

Replaces only SKILLS_DIR/blender-character-decision-loop, and only if that folder is this skill.
"""
import shutil
import sys
from pathlib import Path

NAME = 'blender-character-decision-loop'; source = Path(__file__).resolve().parent / 'skills' / NAME
if len(sys.argv) != 2: sys.exit(__doc__)
dest = Path(sys.argv[1]).expanduser() / NAME
if dest.exists():
    if not (dest / 'SKILL.md').exists() or 'name: ' + NAME not in (dest / 'SKILL.md').read_text(encoding='utf8'): sys.exit(f'Refusing: {dest} is not this skill.')
    shutil.rmtree(dest)
shutil.copytree(source, dest, ignore=shutil.ignore_patterns('__pycache__', '.venv', '.work')); print('Installed', dest)
