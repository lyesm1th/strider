import io, json, tarfile, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from launcher_engine import HTTPSGitHubSource
class HTTPSTest(unittest.TestCase):
 def test_fetch(self):
  with tempfile.TemporaryDirectory() as d:
   s=HTTPSGitHubSource(d,token='test');self.assertTrue(s.base.endswith('/lyesm1th/strider'))
   with patch.object(s,'request',return_value=json.dumps({'sha':'a'*40}).encode()) as req:
    self.assertEqual(s.fetch(),'a'*40);req.assert_called_once_with('/commits/main',1024*1024)
 def test_stage(self):
  with tempfile.TemporaryDirectory() as d:
   s=HTTPSGitHubSource(d,token='test');b=io.BytesIO()
   with tarfile.open(fileobj=b,mode='w:gz') as t:
    for name,data in [('root/app.py',b'pass'),('root/data/real.sqlite3',b'private'),('root/../escape',b'bad')]:
     m=tarfile.TarInfo(name);m.size=len(data);t.addfile(m,io.BytesIO(data))
   with patch.object(s,'request',return_value=b.getvalue()),patch('launcher_engine.validate_release'):
    p=s.stage('a'*40);self.assertTrue((p/'app.py').exists());self.assertFalse((p/'data').exists());self.assertFalse((p.parent/'escape').exists())
 def test_private_token_required(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaises(RuntimeError):HTTPSGitHubSource(d).fetch()
