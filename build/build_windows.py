"""Build on Windows x64. Output contains the entire runtime, not a downloader."""
import argparse, hashlib, json, os, shutil, subprocess, sys
from pathlib import Path

SOURCE=Path(__file__).resolve().parents[1]

def run(args,**kw):
    print('>',str(args[0]),flush=True)
    subprocess.run([str(a) for a in args],check=True,**kw)

def main():
    p=argparse.ArgumentParser();p.add_argument('--work',type=Path,required=True);a=p.parse_args()
    if os.name!='nt' or sys.maxsize<=2**32:raise SystemExit('Windows x64 Python is required on the build host')
    work=a.work.resolve()
    if work.exists():raise SystemExit('Choose a new build directory')
    work.mkdir(parents=True)
    runtime=work/'runtime';native=work/'native';seed=work/'seed';output=work/'output';native.mkdir();seed.mkdir();output.mkdir()
    base=Path(sys.base_prefix)
    # Full CPython distribution, including Tcl/Tk, SSL, SQLite, VC runtime and licenses.
    shutil.copytree(base,runtime,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo','site-packages','Scripts','include','libs','Doc','Tools','.git'))
    site=runtime/'Lib'/'site-packages';site.mkdir(parents=True,exist_ok=True)
    run([sys.executable,'-m','pip','install','--disable-pip-version-check','--only-binary=:all:','--target',site,'boto3>=1.34,<2','cryptography>=46,<51'])
    for path in ['python.exe','pythonw.exe','Lib','DLLs','tcl','LICENSE.txt']:
        if not (runtime/path).exists():raise RuntimeError('Incomplete embedded runtime: '+path)
    env=os.environ.copy();env['PATH']=str(runtime)+';'+str(Path(os.environ['SystemRoot'])/'System32')+';'+os.environ['SystemRoot'];env['PYTHONHOME']=str(runtime);env['PYTHONNOUSERSITE']='1';env.pop('PYTHONPATH',None)
    run([runtime/'python.exe','-s','-B','-c','import tkinter, ssl, sqlite3, boto3, botocore; assert tkinter.Tcl().eval("info patchlevel"); assert sqlite3.connect(":memory:").execute("select 1").fetchone()==(1,); print("BUNDLED_RUNTIME_OK",boto3.__version__)'],env=env,cwd=work)
    sys.path.insert(0,str(SOURCE));from launcher_engine import runtime_allowed
    for f in SOURCE.rglob('*'):
        if f.is_file() and not f.is_symlink():
            rel=f.relative_to(SOURCE).as_posix()
            if runtime_allowed(rel) or rel=='install.py':
                dest=seed/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,dest)
    # Only the public verification key is compiled into the installer.
    if pin:=os.environ.get('STRIDER_UPDATE_VERIFY_KEY'):
        from signed_updates import public_bytes,KEY_PATH
        (seed/KEY_PATH).write_text(public_bytes(pin).hex()+'\n',encoding='ascii')
    run([runtime/'python.exe','-s','-B','-c','from launcher_engine import validate_release; validate_release(".")'],cwd=seed,env=env|{'STRIDER_BUNDLED':'1'})
    for name in ['Strider.c','Strider.rc']:shutil.copyfile(SOURCE/'build'/name,native/name)
    shutil.copyfile(SOURCE/'assets'/'strider.ico',native/'strider.ico')
    vswhere=Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio'/'Installer'/'vswhere.exe'
    vs=subprocess.check_output([str(vswhere),'-latest','-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath'],text=True).strip()
    if not vs:raise RuntimeError('Visual Studio C++ build tools are missing on build host')
    vc=Path(vs)/'VC'/'Auxiliary'/'Build'/'vcvars64.bat'
    cmd=native/'compile.cmd';cmd.write_text(f'@echo off\r\ncall "{vc}"\r\nif errorlevel 1 exit /b 1\r\nrc.exe /nologo Strider.rc\r\nif errorlevel 1 exit /b 1\r\ncl.exe /nologo /O2 /MT /W4 /utf-8 Strider.c Strider.res /link /SUBSYSTEM:WINDOWS /OUT:Strider.exe user32.lib shell32.lib\r\n',encoding='utf-8')
    run(['cmd.exe','/d','/c',cmd],cwd=native)
    if not (native/'Strider.exe').is_file():raise RuntimeError('Native launcher build failed')
    iscc=Path(os.environ['ProgramFiles(x86)'])/'Inno Setup 6'/'ISCC.exe'
    if not iscc.exists():raise RuntimeError('Inno Setup 6.3+ is missing on build host')
    version=json.loads((SOURCE/'version.json').read_text())['version']
    run([iscc,'/D'+f'BuildRoot={work}','/D'+f'Version={version}',SOURCE/'build'/'Strider.iss'])
    setup=output/'Strider-Setup.exe'
    if not setup.is_file():raise RuntimeError('Installer was not produced')
    digest=hashlib.sha256(setup.read_bytes()).hexdigest();(output/'Strider-Setup.sha256').write_text(digest+'  Strider-Setup.exe\n',encoding='ascii')
    print('INSTALLER_BUILT',setup,setup.stat().st_size,digest,flush=True)

if __name__=='__main__':main()

