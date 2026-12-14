"""Create only the allowlisted runtime package. No local configuration is read."""
import hashlib
import sys
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from launcher_engine import runtime_allowed
from public_updates import APP,SUM

def package(src,out):
    src=Path(src);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(out/APP,'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(src.rglob('*')):
            if f.is_symlink() or not f.is_file():continue
            rel=f.relative_to(src).as_posix()
            if runtime_allowed(rel):z.write(f,rel)
    sha=hashlib.sha256((out/APP).read_bytes()).hexdigest()
    (out/SUM).write_text(sha+'  '+APP+'\n',encoding='ascii')
    return sha

if __name__=='__main__':package(ROOT,Path(sys.argv[1]))
