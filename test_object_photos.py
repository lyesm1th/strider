"""Local HTTP integration for photo access, metadata and isolated storage."""
import base64
import http.cookiejar
import io
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from core import connect,init,password
from app import clean_photo

# Test image generated from Pillow separately; production and tests need no Pillow.
JPEG=base64.b64decode('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAADAAMDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDgKKKK6jmP/9k=')
APP1=b'\xff\xe1\x00\x10private-camera'
WITH_META=JPEG[:2]+APP1+JPEG[2:]


class PhotoTest(unittest.TestCase):
 def test_marker_validation(self):
  self.assertNotIn(b'private-camera',clean_photo(WITH_META))
  for raw in [JPEG[:-2],JPEG+b'<svg>',b'not jpeg',JPEG[:2]+b'\xff\xe1\xff\xff'+JPEG[2:]]:
   with self.assertRaises(ValueError):clean_photo(raw)
 def test_http(self):
  with tempfile.TemporaryDirectory() as d:
   home=Path(d);db=home/'data'/'database'/'real.sqlite3'
   c=connect(db);init(c)
   for name,role in [('Admin','admin'),('Manager','manager')]:
    c.execute('INSERT INTO users(name,password,role) VALUES(?,?,?)',(name,password('Test-password-123'),role))
   c.execute("INSERT INTO objects(source,official_id,title,owner) VALUES('test','a','Object A',1),('test','b','Object B',NULL)")
   c.commit();c.close()
   with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
   p=subprocess.Popen([sys.executable,'app.py','--port',str(port)],env=os.environ|{'STRIDER_DB':str(db)},stdout=subprocess.PIPE)
   try:
    self.assertIn(b'Strider:',p.stdout.readline())
    base=f'http://127.0.0.1:{port}'
    def user(name=None):
     op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
     def call(path,body=None,st=200):
      req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type':'application/json'} if body is not None else {})
      try:r=op.open(req,timeout=8)
      except urllib.error.HTTPError as e:r=e
      with r:
       data=r.read()
       self.assertEqual(r.status,st,data[:300])
       return data if r.headers.get_content_type()=='image/jpeg' else json.loads(data)
     if name:call('/api/login',dict(name=name,password='Test-password-123'))
     return call
    anon,admin,mgr=user(),user('Admin'),user('Manager')
    a='/api/object-photos/1';b='/api/object-photos/2'
    payload={'action':'upload','image':base64.b64encode(WITH_META).decode()}
    anon(a,st=401);mgr(a,payload,403);admin(a,{'action':'upload','image':'aW52YWxpZA=='},400)
    pid=admin(a,payload,201)['id']
    self.assertEqual(admin(a)['items'][0]['id'],pid)
    self.assertFalse(mgr(a)['items'][0]['can_delete'])
    self.assertNotIn(b'private-camera',admin(a+'/'+pid))
    admin(b+'/'+pid,st=404)
    self.assertTrue((home/'data'/'media.sqlite3').is_file())
    with sqlite3.connect(db) as main:self.assertIsNone(main.execute("SELECT 1 FROM sqlite_master WHERE name='photos'").fetchone())
    admin(a+'/'+pid,{'action':'delete'})
    self.assertEqual(admin(a)['items'],[])
   finally:
    p.terminate();p.wait(timeout=5);p.stdout.close()
