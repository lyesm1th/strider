import os, sqlite3, tempfile, unittest
from contextlib import closing
from pathlib import Path
from cloud_backup import database_path, migrate_database_layout, verify
from launcher_engine import Runtime, install, read_json, validate_release
from core import connect, init, ingest

SOURCE=Path(__file__).resolve().parent
class LayoutTest(unittest.TestCase):
    def test_clean_install_is_structured(self):
        with tempfile.TemporaryDirectory() as td:
            root=install(Path(td)/'Strider', SOURCE)
            self.assertEqual({p.name for p in root.iterdir()}, {'app','launcher','config','state','data','backups','logs','updates','runtime','reports'})
            self.assertEqual(Runtime(root).db, root/'data'/'database'/'real.sqlite3')
            src=Runtime(root).folder()
            self.assertTrue((src/'app.py').is_file())
            self.assertFalse((src/'test_strider.py').exists())
            self.assertFalse((src/'README.md').exists())
            validate_release(src)
    def test_legacy_db_migration(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); old=root/'data'/'real.sqlite3'
            with closing(connect(old)) as c:
                init(c);ingest(c,'sample',[{'object_id':'o','document_id':'d','title':'Склад'}]);c.commit()
                c.execute("INSERT INTO users(id,name,password,role) VALUES(1,'test','hash','admin')")
                c.execute("INSERT INTO notes(object_id,author,text,created) VALUES(1,1,'Preserve','2026-01-01')");c.commit()
            self.assertEqual(database_path(root),old)
            migrate_database_layout(root)
            new=database_path(root)
            self.assertEqual(new,root/'data'/'database'/'real.sqlite3');self.assertFalse(old.exists());verify(new)
            with closing(sqlite3.connect(new)) as c:self.assertEqual(c.execute('SELECT text FROM notes').fetchone()[0],'Preserve')
            self.assertEqual(len(list((root/'backups'/'legacy-layout').glob('*.sqlite3'))),1)
            migrate_database_layout(root);self.assertTrue(new.exists())
    def test_dual_db_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);old=root/'data'/'real.sqlite3';new=root/'data'/'database'/'real.sqlite3'
            for p in [old,new]:
                with closing(connect(p)) as c:init(c)
            with self.assertRaises(RuntimeError):migrate_database_layout(root)
            self.assertTrue(old.exists());self.assertTrue(new.exists())
if __name__=='__main__':unittest.main()
