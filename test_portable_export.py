import gzip
import hashlib
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from cloud_backup import database_path, export_portable
from core import connect, init


class PortableExportTest(unittest.TestCase):
    def test_snapshot_reports_credentials_and_versioned_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            outer=Path(tmp)
            root=outer/'app'
            db=connect(database_path(root))
            init(db)
            db.execute("INSERT INTO users VALUES(1,'manager','test-secret-hash','manager')")
            db.execute("INSERT INTO sessions VALUES('private-token',1,'2099')")
            db.execute("INSERT INTO objects(id,source,official_id,title) VALUES(1,'edessb','test','Склад')")
            db.execute("INSERT INTO notes VALUES(1,1,1,'Перевірити ворота','2026')")
            db.execute("INSERT INTO registry_runs(id,regions,state,requested,updated) VALUES(1,'[]','done','x','x')")
            name='strider-ukraine-2026-12-1.jsonl.gz'
            db.execute('INSERT INTO national_reports VALUES(1,?,?,?,?,?,?)',('2026','2026-12',name,'hash',1,'{}'))
            db.commit()
            reports=root/'reports';reports.mkdir()
            raw=gzip.compress(b'{"schema":"demo"}\n')
            (reports/name).write_bytes(raw)
            (reports/'private.exe').write_bytes(b'not exported')
            target=outer/'local.zip'
            result=export_portable(root,target)
            self.assertEqual(result['reports'],1)
            with zipfile.ZipFile(target) as z:
                self.assertEqual(set(z.namelist()),{'data/database/real.sqlite3','reports/'+name,'RESTORE.txt','manifest.json'})
                manifest=json.loads(z.read('manifest.json'))
                for member in manifest['files']:
                    self.assertEqual(hashlib.sha256(z.read(member['path'])).hexdigest(),member['sha256'])
                self.assertEqual(z.read('reports/'+name),raw)
                blob=z.read('data/database/real.sqlite3')
                self.assertNotIn(b'private-token',blob)
                self.assertNotIn(b'test-secret-hash',blob)
                rebuilt=outer/'isolated.sqlite3';rebuilt.write_bytes(blob)
                with sqlite3.connect(rebuilt) as copy:
                    self.assertEqual(copy.execute('SELECT text FROM notes').fetchone()[0],'Перевірити ворота')
                    self.assertEqual(copy.execute('SELECT count(*) FROM sessions').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT token FROM sessions').fetchone()[0],'private-token')
            db.close()
            sync=outer/'sync';sync.mkdir()
            a=export_portable(root,sync,sync_folder=True)
            b=export_portable(root,sync,sync_folder=True)
            self.assertNotEqual(a['path'],b['path'])
            self.assertEqual(len(list(sync.glob('*.zip'))),2)
            with self.assertRaises(ValueError):export_portable(root,root,sync_folder=True)
            with self.assertRaises(ValueError):export_portable(root,target)
            (reports/name).unlink()
            with self.assertRaises(FileNotFoundError):export_portable(root,outer/'missing.zip')
            self.assertFalse((outer/'missing.zip').exists())
