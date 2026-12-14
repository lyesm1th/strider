"""One-time per-user installation; no admin rights or portable database."""
import argparse,os,shutil,subprocess,sys
from pathlib import Path
from launcher_engine import DEFAULT_ROOT,DEFAULT_REPO,install,validate_release,console_python,Runtime,read_json,copy_release,singleton,atomic_json

def shortcuts(root,startup=True):
    if os.name!='nt':return
    python=Path(sys.executable);pythonw=python.with_name('pythonw.exe');python=pythonw if pythonw.exists() else python
    env=os.environ.copy();env.update(STRIDER_PY=str(python),STRIDER_HOME=str(root),STRIDER_AUTOSTART='1' if startup else '0')
    ps=r'''
$ErrorActionPreference='Stop'
$ws=New-Object -ComObject WScript.Shell
$paths=@([Environment]::GetFolderPath('Desktop'))
if($env:STRIDER_AUTOSTART -eq '1'){$paths+= [Environment]::GetFolderPath('Startup')}
foreach($path in $paths){
  $link=$ws.CreateShortcut((Join-Path $path 'Strider Launcher.lnk'))
  $link.TargetPath=$env:STRIDER_PY
  $link.Arguments='"'+(Join-Path $env:STRIDER_HOME 'launcher\bootstrap.py')+'"'
  if($path -eq [Environment]::GetFolderPath('Startup')){$link.Arguments+=' --minimized'}
  $link.WorkingDirectory=$env:STRIDER_HOME
  $link.Description='Strider'
  $link.IconLocation=(Join-Path $env:STRIDER_HOME 'launcher\strider.ico') + ',0'
  $link.Save()
}
'''
    subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',ps],env=env,check=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,default=DEFAULT_ROOT)
    p.add_argument('--repo',default=DEFAULT_REPO)
    p.add_argument('--no-autostart',action='store_true')
    p.add_argument('--no-launch',action='store_true')
    p.add_argument('--no-shortcuts',action='store_true',help='Shortcuts are owned by native Windows Setup')
    p.add_argument('--bundled',action='store_true',help='Use the private bundled runtime and dependencies')
    p.add_argument('--publish-initial',action='store_true')
    a=p.parse_args()
    if sys.version_info<(3,10):raise SystemExit('Потрібен Python 3.10 або новіший')
    src=Path(__file__).resolve().parent
    import tkinter
    if a.bundled:
        import boto3,ssl,sqlite3
        os.environ['PYTHONNOUSERSITE']='1';os.environ.pop('PYTHONPATH',None);os.environ['STRIDER_BUNDLED']='1'
    print('Перевірка початкової збірки…',flush=True)
    validate_release(src)
    root=a.root.resolve();root.mkdir(parents=True,exist_ok=True)
    from cloud_backup import migrate_database_layout
    from uuid import uuid4
    def ver(path):return tuple(int(x) for x in read_json(path/'version.json')['version'].split('.'))
    # The same lock guards legacy and native installs. Data and credentials are never copied from the seed.
    with singleton(root):
        migrate_database_layout(root)
        root=install(root,src,a.repo)
        current=Runtime(root)
        if ver(src)>ver(current.folder()):
            release='seed-'+read_json(src/'version.json')['version'];dest=current.folder(release)
            if not dest.exists():
                tmp=dest.with_name(dest.name+'.'+uuid4().hex+'.tmp')
                try:copy_release(src,tmp);os.replace(tmp,dest)
                finally:shutil.rmtree(tmp,ignore_errors=True)
            try:current.apply(release)
            finally:current.stop()
    if not a.no_shortcuts:
        try:shortcuts(root,not a.no_autostart)
        except Exception as e:print('Не вдалося створити ярлики:',e)
    print('Встановлено:',root)
    if not a.no_launch:
        native=root/'Strider.exe'
        if native.is_file() and os.name=='nt':subprocess.Popen([str(native)],cwd=root)
        else:
            python=Path(sys.executable);pythonw=python.with_name('pythonw.exe')
            subprocess.Popen([str(pythonw if os.name=='nt' and pythonw.exists() else python),str(root/'launcher'/'bootstrap.py')],cwd=root)

if __name__=='__main__':main()
