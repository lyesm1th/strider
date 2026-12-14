"""Stable launcher entrypoint. Current release owns its own launcher UI."""
import argparse,json,os,re,sys,inspect
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent);p.add_argument('--minimized',action='store_true');a=p.parse_args()
root=a.root.resolve();release=json.loads((root/'state'/'current.json').read_text(encoding='utf-8'))['release']
if not re.fullmatch(r'seed-[0-9]+\.[0-9]+\.[0-9]+|[0-9a-f]{40,64}',release):raise SystemExit('Invalid release identifier')
sys.path.insert(0,str(root/'app'/'versions'/release))
from launcher_ui import main
if 'minimized' in inspect.signature(main).parameters: main(root,minimized=a.minimized)
else: main(root)
