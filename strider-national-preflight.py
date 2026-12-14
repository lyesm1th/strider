"""Read-only Strider v0.3.14 report/DB verifier; no portal calls."""
import argparse, gzip, json, sqlite3
from pathlib import Path
from urllib.parse import quote

def verify(db, directory):
    c=sqlite3.connect('file:'+quote(str(db.resolve()),safe='/:')+'?mode=ro', uri=True)
    c.row_factory=sqlite3.Row
    c.execute('BEGIN')
    notes=[]
    reports=[]
    sweep=None
    def check(ok, where, label):
        if not ok: notes.append(f'{where}: {label}')
    try:
        check(c.execute('PRAGMA quick_check').fetchone()[0]=='ok','SQLite','quick_check failed')
        files=list(c.execute('''SELECT n.*,r.kind,r.state,r.regions FROM national_reports n
            JOIN registry_runs r ON n.run_id=r.id ORDER BY n.run_id'''))
        seen=set()
        for r in files:
            name=r['filename']; path=directory/name; where=f"run {r['run_id']}"
            if path.parent!=directory or path.is_symlink() or not path.is_file():
                check(False,where,'missing, unsafe or symlinked report');continue
            expected={a[0] for a in c.execute('''SELECT o.official_id FROM national_report_objects m
                JOIN objects o ON o.id=m.object_id WHERE m.run_id=?''',(r['run_id'],))}
            keys=set(); count=0
            try:
                with gzip.open(path,'rt',encoding='utf-8') as f:
                    header=json.loads(next(f))
                    info={'kind':r['kind'],'count':r['count'],'scope':header.get('scope'),'periods':header.get('source_periods')}
                    reports.append(info)
                    check(header.get('schema')=='strider/ukraine-v1' and header.get('run_id')==r['run_id'] and
                          header.get('month')==r['month'],where,'report header does not match catalog')
                    check(header.get('feed')==('archive' if r['kind']=='archive' else 'public-live'),where,'wrong feed')
                    scope='UA' if r['kind']=='archive' else json.loads(r['regions'])
                    check(header.get('scope')==scope,where,'report scope differs from catalog')
                    for line in f:
                        asset=json.loads(line); oid=asset['official_id']; count+=1
                        check(oid not in keys and oid not in seen,where,f'duplicate record at row {count}')
                        check(isinstance(asset.get('documents'),list),where,f'invalid documents field at row {count}')
                        keys.add(oid)
                check(count==r['count'],where,'line count differs from catalog')
                check(keys==expected,where,f'{len(keys-expected)} unexpected; {len(expected-keys)} indexed objects missing')
                seen.update(keys)
            except (OSError,ValueError,KeyError,StopIteration,TypeError,EOFError) as e:
                check(False,where,'invalid archive: '+type(e).__name__)
        row=c.execute('SELECT id,state,first,last,full,exhaustive,report_id,retry_after,hold_kind FROM live_sweeps ORDER BY id DESC LIMIT 1').fetchone()
        if row:
            sweep=dict(row)
            sweep['areas']=[dict(x) for x in c.execute('''SELECT state,count(*) AS regions, sum(unresolved) AS unresolved
                FROM live_sweep_areas WHERE sweep=? GROUP BY state''',(row['id'],))]
            sweep['issues']=[dict(x) for x in c.execute('''SELECT state,count(*) AS cards FROM live_sweep_issues
                WHERE sweep=? GROUP BY state''',(row['id'],))]
            if row['state']=='done':
                check(any(x['run_id']==row['report_id'] for x in files),'live sweep','done but no catalog report')
        return {'reports':reports,'unique_objects':len(seen),'sweep':sweep,'errors':notes[:50],'error_count':len(notes)}
    finally:c.close()

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('sqlite',type=Path)
    ap.add_argument('reports',type=Path)
    args=ap.parse_args()
    result=verify(args.sqlite,args.reports.resolve())
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(1 if result['error_count'] else 0)
