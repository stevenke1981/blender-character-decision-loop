"""One local command to bind/reuse, correct, reopen, validate and capture."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def capture_window(out, capture, encode):
    for retry in (False, True):
        folder = out/'retry' if retry else out
        capture(retry)
        try:
            encode(folder, 'window')
        except subprocess.CalledProcessError:
            audit = folder/'window-frames.json'
            if retry or not audit.exists() or read(audit)['status'] != 'FAIL':
                raise
            print('Window alignment failed. Retaining original PNGs and retrying with OpenGL.', flush=True)
            continue
        if retry:
            for ext in ('mp4','jpg'):
                name = 'blender-window.'+ext
                shutil.copyfile(folder/name, out/name)
        return str(folder.relative_to(out))


def wait_window(cmd, env, marker):
    # A changed session belongs to the user. Do not terminate or retry that process.
    proc = subprocess.Popen(cmd, env=env)
    while proc.poll() is None:
        if marker.exists():
            raise RuntimeError(marker.read_text(encoding='utf8'))
        time.sleep(.25)
    if marker.exists():
        raise RuntimeError(marker.read_text(encoding='utf8'))
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode,cmd)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source',type=Path)
    ap.add_argument('--out',required=True,type=Path)
    ap.add_argument('--map',type=Path,help='JSON mapping standard FK roles to existing bone names')
    ap.add_argument('--joints',type=Path,help='Joint landmarks for an unbound template')
    ap.add_argument('--hand-skill',type=Path,help='Verified companion skill folder')
    ap.add_argument('--glb',type=Path,help='Check a supplied GLB instead of exporting a static skin')
    ap.add_argument('--blender',default='blender')
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--check-only',action='store_true',help='Validate rig and GLB, skip rendering')
    mode.add_argument('--no-window',action='store_true',help='Skip the desktop UI capture')
    args = ap.parse_args()
    src = args.source.resolve(strict=True)
    out = args.out.resolve()
    if src.suffix.lower() != '.blend' or not src.is_file() or out.exists():
        ap.error('Supply an existing .blend and a NEW output directory')
    env = os.environ.copy()
    if args.hand_skill:
        env['BLENDER_HAND_MODULE'] = str((args.hand_skill/'scripts/anatomy.py').resolve(strict=True))
    elif not (HERE/'_hand_anatomy.py').is_file() and len(HERE.parents)>3:
        module = HERE.parents[3]/'blender-hand-modeling/scripts/anatomy.py'
        if module.is_file():
            env.setdefault('BLENDER_HAND_MODULE',str(module))
    if not args.check_only:
        import PIL, numpy
        if not all(shutil.which(x) for x in ('ffmpeg','ffprobe')):
            ap.error('Install ffmpeg with libx264 and ffprobe first')
    state = dict(status='FAIL', stages=[], window='NOT_RUN', video='NOT_RUN')
    rig = out/'rigged.blend'

    def run(cmd, stage, marker=None):
        start = time.monotonic()
        item = dict(stage=stage,status='FAIL')
        state['stages'].append(item)
        print('Running',stage,flush=True)
        try:
            if marker:
                wait_window(cmd,env,marker)
            else:
                subprocess.run(cmd,check=True,env=env)
            item['status'] = 'PASS'
        finally:
            item['seconds'] = round(time.monotonic()-start,3)

    def blender(script, *extra, source=rig, window=False, retry=False):
        flags = ['-p','40','60','1280','800'] if window else ['-b']
        if retry:
            flags += ['--gpu-backend','opengl']
        marker = (out/'retry' if retry else out)/'window-paused.txt' if window else None
        stage = ' '.join([script,*[s for s in extra if str(s).startswith('--')]])
        run([args.blender,'--factory-startup',*flags,'--disable-autoexec',source,'--python-exit-code','1',
             '-P',HERE/(script+'.py'),'--',*extra],stage,marker)

    def encode(directory, kind):
        run([sys.executable, HERE/'encode_motion.py',directory,kind], 'encode '+kind)

    def capture(retry):
        options = ['--redraw','--retry'] if retry else []
        blender('record_motion','--window',*options,window=True,retry=retry)

    options = []
    for flag, path in [('--map',args.map),('--joints',args.joints)]:
        if path:
            options.extend([flag,path.resolve(strict=True)])
    try:
        blender('rig_motion','--out',out,*options,source=src)
        binding = read(out/'binding.json')
        state.update(reused=binding['reused'],hem=binding['hem']['status'])
        if binding['wardrobe']:
            blender('check_wardrobe')
        blender('check_motion')
        check = read(out/'motion-check.json')
        state['lining_review'] = check.get('hem',{}).get('lining_review',False)
        glb = ['--glb',args.glb.resolve(strict=True)] if args.glb else []
        blender('check_skin',*glb)
        if not args.check_only:
            if state['hem'] != 'N/A':
                blender('record_motion','--hem-preview')
            blender('record_motion','--preview')
            blender('record_motion')
            encode(out,'clean')
            if check['hands']:
                blender('record_motion','--hands')
                encode(out,'hands')
            state['video'] = 'PASS'
            if not args.no_window:
                state['window'] = 'FAIL'
                state['window_audit_directory'] = capture_window(out,capture,encode)
                state['window'] = 'PASS'
        state['status'] = 'PASS'
    finally:
        if out.is_dir() and not (out/'automation.json').exists():
            (out/'automation.json').write_text(json.dumps(state,indent=2),encoding='utf8')
        print(json.dumps(state,indent=2))


if __name__ == '__main__':
    main()
