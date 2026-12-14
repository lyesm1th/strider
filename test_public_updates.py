import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from public_updates import PublicReleaseSource,META,REPO,APP,SUM
from build.package_public_update import package

class PublicUpdates(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        path=self.root/'package'
        self.sha=package(Path(__file__).resolve().parent,path)
        self.release=json.loads((Path(__file__).resolve().parent/'version.json').read_text())['version']
        self.base=f'https://github.com/{REPO}/releases/download/v{self.release}/'
        self.bin=(path/APP).read_bytes()
        self.meta={'tag_name':'v'+self.release,'draft':False,'prerelease':False,'assets':[
            {'name':n,'browser_download_url':self.base+n,'size':(path/n).stat().st_size}
            for n in (APP,SUM)]}
        self.meta['assets'][0]['digest']='sha256:'+self.sha
        self.files={self.base+APP:self.bin,self.base+SUM:(path/SUM).read_bytes()}
        self.requests=[]
        def read(url,limit):
            self.requests.append(url)
            return json.dumps(self.meta).encode() if url==META else self.files[url]
        self.s=PublicReleaseSource(self.root,reader=read)

    def test_verified_public_stage_and_no_reinstall(self):
        sha=self.s.fetch('0.0.0');self.assertEqual(sha,self.sha)
        dest=self.s.stage(sha)
        self.assertTrue((dest/'public_updates.py').is_file())
        self.assertFalse((dest/'build').exists())
        self.assertFalse((dest/'config').exists())
        self.assertEqual((dest/'version.json').read_text(),(Path(__file__).parent/'version.json').read_text())
        self.requests.clear()
        self.assertIsNone(self.s.fetch(self.release))
        self.assertEqual(self.requests,[META])

    def test_bad_payload_is_not_staged(self):
        sha=self.s.fetch('0.0.0')
        self.files[self.base+APP]=self.bin[:-1]+bytes([self.bin[-1]^1])
        with self.assertRaises(ValueError):self.s.stage(sha)
        self.assertFalse((self.root/'app/versions').exists())

    def test_manifest_authenticity_and_url(self):
        self.meta['assets'][0]['digest']='sha256:'+'0'*64
        with self.assertRaises(ValueError):self.s.fetch('0.0.0')
        self.meta['assets'][0]['browser_download_url']='https://example.org/Strider-App.zip'
        with self.assertRaises(ValueError):self.s.fetch('0.0.0')

    def test_runtime_zip_has_no_credentials_or_work_data(self):
        with ZipFile(self.root/'package'/APP) as z:
            names=z.namelist()
        self.assertTrue(all(not n.startswith(('data/','config/','backups/','.git/')) for n in names))
        self.assertTrue(all(not n.endswith(('.sqlite3','.dpapi','.pem','.key')) for n in names))

if __name__=='__main__':unittest.main()
