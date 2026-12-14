"""Launcher and R2 unit tests on temporary data; no real external credentials or services."""
from contextlib import closing
import datetime as dt
import io
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cloud_backup import atomic_json, download, list_backups, logical_digest, run_once, sha256, snapshot, test_connection, upload, verify
from core import connect, init, ingest
from launcher_engine import DEFAULT_REPO, GitSource, allowed, install, read_json, singleton
from publish_seed import MARKER, publish

SOURCE=Path(__file__).resolve().parent


class Missing(Exception):
    response={'Error':{'Code':'404'}}


class FakeS3:
    def __init__(self):
        self.store={}; self.writes=0; self.fail=False
    def put_object(self,Bucket,Key,Body,ContentType=None):
        if self.fail: raise OSError('fake offline')
        self.store[(Bucket,Key)]=(bytes(Body),{},dt.datetime.now(dt.timezone.utc))
    def get_object(self,Bucket,Key):
        return {'Body':io.BytesIO(self.store[(Bucket,Key)][0])}
    def delete_object(self,Bucket,Key):
        self.store.pop((Bucket,Key),None)
    def head_object(self,Bucket,Key):
        if self.fail: raise OSError('fake offline')
        if (Bucket,Key) not in self.store: raise Missing()
        b,m,d=self.store[(Bucket,Key)]
        return {'ContentLength':len(b),'Metadata':m}
    def upload_file(self,filename,bucket,key,ExtraArgs):
        if self.fail: raise OSError('fake offline')
        self.store[(bucket,key)]=(Path(filename).read_bytes(),dict(ExtraArgs['Metadata']),dt.datetime.now(dt.timezone.utc));self.writes+=1
    def download_file(self,bucket,key,filename):
        Path(filename).write_bytes(self.store[(bucket,key)][0])
    def get_paginator(self,name):
        return self
    def paginate(self,Bucket,Prefix):
        yield {'Contents':[{'Key':k,'Size':len(v[0]),'LastModified':v[2]} for (b,k),v in self.store.items() if b==Bucket and k.startswith(Prefix)]}


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)/'home'
        self.root.mkdir()
        self.db=self.root/'data'/'real.sqlite3'
        self.c=connect(self.db);init(self.c)
        self.c.execute("INSERT INTO users(id,name,password,role) VALUES(1,'test','hash','admin')")
        self.c.execute("INSERT INTO sessions VALUES('synthetic-token',1,'2030-01-01')")
        self.c.execute("INSERT INTO import_previews VALUES('synthetic-preview',1,'fingerprint','2030-01-01')")
        self.c.commit()
        ingest(self.c,'test',[{'document_id':'d','object_id':'o','title':'Test warehouse','modified':'2026-01-01'}])
        self.c.execute("INSERT INTO notes(object_id,author,text,created) VALUES(1,1,'Keep me','2026-01-01')")
        self.c.commit()
        self.cfg={'provider':'s3','endpoint_url':'https://'+'0'*32+'.r2.cloudflarestorage.com','bucket':'strider-backups','prefix':'strider/production/test-pc','interval_hours':6,'retry_minutes':5,'local_retention_days':30}
        atomic_json(self.root/'config'/'cloud.json',self.cfg)
    def tearDown(self):
        self.c.close();self.tmp.cleanup()
    def test_snapshot_sanitizes_tokens_without_touching_live(self):
        path=snapshot(self.db,self.root/'backups')
        verify(path)
        with closing(sqlite3.connect(path)) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM sessions').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT count(*) FROM import_previews').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT text FROM notes').fetchone()[0],'Keep me')
        self.assertEqual(self.c.execute('SELECT count(*) FROM sessions').fetchone()[0],1)
        self.assertNotIn(b'synthetic-token',path.read_bytes())
        self.assertNotIn(b'synthetic-preview',path.read_bytes())
    def test_logical_digest_ignores_session_changes(self):
        p=snapshot(self.db,self.root/'backups')
        self.c.execute("UPDATE sessions SET token='different-synthetic-token'");self.c.commit()
        q=snapshot(self.db,self.root/'backups')
        self.assertEqual(logical_digest(p),logical_digest(q))
    def test_cloud_upload_restore_and_no_overwrite(self):
        p=snapshot(self.db,self.root/'backups')
        cloud=FakeS3();self.assertTrue(test_connection(self.cfg,s3=cloud));self.assertEqual(len(cloud.store),0)
        receipt=upload(p,self.cfg,s3=cloud)
        self.assertEqual(cloud.writes,1)
        self.assertEqual(upload(p,self.cfg,s3=cloud)['key'],receipt['key']);self.assertEqual(cloud.writes,1)
        self.assertEqual(list_backups(self.cfg,s3=cloud)[0]['key'],receipt['key'])
        dst=self.root/'restore'/'copy.sqlite3'
        download(self.cfg,receipt['key'],dst,s3=cloud)
        self.assertEqual(sha256(p),sha256(dst))
        self.assertRaises(FileExistsError,download,self.cfg,receipt['key'],dst,s3=cloud)
        b,m,d=cloud.store[(self.cfg['bucket'],receipt['key'])];cloud.store[(self.cfg['bucket'],receipt['key'])]=(b+b'bad',m,d)
        bad=self.root/'restore'/'bad.sqlite3'
        self.assertRaises(ValueError,download,self.cfg,receipt['key'],bad,s3=cloud)
        self.assertFalse(bad.exists())
    def test_cloud_retry_and_unchanged(self):
        cloud=FakeS3();cloud.fail=True
        status=run_once(self.root,True,s3=cloud)
        self.assertEqual(status['cloud_status'],'error')
        self.assertTrue(Path(status['local_path']).is_file())
        self.assertEqual(len(list((self.root/'backups'/'scheduled').glob('*.sqlite3'))),1)
        cloud.fail=False
        status=run_once(self.root,True,s3=cloud)
        self.assertEqual(status['cloud_status'],'verified');self.assertEqual(cloud.writes,1)
        self.c.execute("UPDATE sessions SET token='new-token'");self.c.commit()
        status=run_once(self.root,True,s3=cloud)
        self.assertEqual(cloud.writes,1);self.assertEqual(len(list((self.root/'backups'/'scheduled').glob('*.sqlite3'))),1)
        self.c.execute("UPDATE notes SET text='Changed'");self.c.commit()
        status=run_once(self.root,True,s3=cloud)
        self.assertEqual(status['cloud_status'],'verified');self.assertEqual(cloud.writes,2)
    def test_install_preserves_existing_data_and_config(self):
        first=Path(self.tmp.name)/'installed'
        install(first,SOURCE)
        self.assertTrue((first/'data'/'imports').is_dir())
        self.assertTrue((first/'data'/'documents').is_dir())
        self.assertTrue((first/'launcher'/'bootstrap.py').is_file())
        self.assertFalse((first/'data'/'real.sqlite3').exists())
        marker=first/'data'/'keep.txt';marker.write_text('persistent')
        cfg=read_json(first/'config'/'cloud.json');cfg['interval_hours']=9;atomic_json(first/'config'/'cloud.json',cfg)
        install(first,SOURCE)
        self.assertEqual(marker.read_text(),'persistent')
        self.assertEqual(read_json(first/'config'/'cloud.json')['interval_hours'],9)
        self.assertEqual(read_json(first/'config'/'cloud.json')['prefix'],cfg['prefix'])
        self.assertTrue(read_json(first/'state'/'current.json')['release'].startswith('seed-'))
    def test_allowed_release_files(self):
        for name in ['data/real.sqlite3','config/cloud.json','backups/a.sqlite3','assets/secret.key','static/../../evil','static/.env','static/keys.dpapi','../app.py','static/x\\y.js']:
            self.assertFalse(allowed(name),name)
        for name in ['app.py','assets/Europe-Kyiv.tz','static/ui.js','credentials.py','version.json']:
            self.assertTrue(allowed(name),name)
    def test_singleton(self):
        with singleton(self.root):
            with self.assertRaises(RuntimeError):
                with singleton(self.root): pass
    @unittest.skipUnless(shutil.which('git'),'Git not installed')
    @unittest.skipUnless(shutil.which("git"), "Legacy developer-only Git test")
    def test_initial_publish_and_git_fetch(self):
        parent=Path(self.tmp.name)/'git';parent.mkdir();bare=parent/'remote.git'
        subprocess.run(['git','init','--bare','--initial-branch=main',str(bare)],check=True,capture_output=True)
        with patch('publish_seed.git',side_effect=lambda args,cwd=None,timeout=300:subprocess.run(['git',*args],cwd=cwd,check=True,capture_output=True,timeout=timeout)):
            self.assertEqual(publish(SOURCE,str(bare),allow_local=True),'published')
            self.assertEqual(publish(SOURCE,str(bare),allow_local=True),'already_published')
        remote=GitSource(self.root,str(bare),allow_local=True)
        sha=remote.fetch();self.assertEqual(sha,remote.fetch())
        files=subprocess.check_output(['git','-C',str(bare),'ls-tree','-r','--name-only','main'],text=True).splitlines()
        self.assertIn('app.py',files);self.assertIn('launcher_ui.py',files);self.assertIn('assets/Europe-Kyiv.tz',files)
        self.assertNotIn('config/cloud.json',files);self.assertFalse(any(f.startswith('data/') for f in files))
        with patch('launcher_engine.validate_release'):
            staged=remote.stage(sha)
        self.assertTrue((staged/'app.py').is_file());self.assertFalse((staged/'data').exists())


if __name__=='__main__': unittest.main()
