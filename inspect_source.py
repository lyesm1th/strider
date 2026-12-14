"""Read a local public export; output structural and coverage statistics, never raw rows."""
from core import *
import argparse,collections
p=argparse.ArgumentParser();p.add_argument('file');p.add_argument('--mapping',help='JSON-файл: канонічне поле -> поле джерела');a=p.parse_args();path=Path(a.file)
try:
 if path.stat().st_size>100*1024**2:raise ValueError('Файл перевищує ліміт 100 МіБ')
 raw=path.read_bytes();rows=parse_file(raw,path.name)
except Exception as e:raise SystemExit('Не вдалося прочитати структуру: '+str(e))
fields=collections.Counter(k for r in rows if isinstance(r,dict) for k in r)
print(json.dumps({'rows':len(rows),'file_sha256':hashlib.sha256(raw).hexdigest(),'fields':dict(fields)},ensure_ascii=False,indent=2))
if a.mapping:
 m=json.loads(Path(a.mapping).read_text(encoding='utf-8'));rows=[{d:r.get(s) for d,s in m.items()} if isinstance(r,dict) else r for r in rows]
good,bad=preview(rows);dates=sorted(r['issued'] for r in good if r.get('issued'));print(json.dumps({'valid':len(good),'rejected':len(bad),'first_issued':dates[0] if dates else None,'last_issued':dates[-1] if dates else None,'coordinates_count':sum('lat'in r and 'lon'in r for r in good),'participants_count':sum(bool(r.get('participants')) for r in good),'denominator':len(good),'rejection_reasons':dict(collections.Counter(x[0] for x in bad))},ensure_ascii=False,indent=2))
