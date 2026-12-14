import hashlib,json,tempfile,unittest
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from signed_updates import R2ReleaseSource,KEY_PATH,MANIFEST,PREFIX,canonical
from build.publish_signed_updates import package

class SignedUpdatesTest(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory();self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.active=self.root/'seed'
        (self.active/'assets').mkdir(parents=True)
        self.key=Ed25519PrivateKey.generate()
        self.raw,self.signed,pin=package(Path(__file__).resolve().parent,self.key)
        self.meta=self.signed['release']
        (self.active/KEY_PATH).write_text(pin)
        (self.active/'version.json').write_text('{"version":"0.3.6"}')
        self.package=PREFIX+'packages/'+self.meta['sha256']+'.zip'
        self.objects={MANIFEST:canonical(self.signed),self.package:self.raw}
        self.source=R2ReleaseSource(self.root,self.active,lambda k,n:self.objects[k])
    def test_download_without_git_token_and_stage(self):
        self.assertEqual(self.source.fetch(),hashlib.sha256(self.raw).hexdigest())
        dest=self.source.stage(self.source.fetch())
        self.assertTrue((dest/'static/index.html').is_file())
        self.assertFalse((dest/'config/cloud.json').exists())
        self.assertEqual(self.source.stage(self.source.fetch()),dest)
    def test_bad_signature_does_not_stage(self):
        self.signed['release']['version']='99.10.10'
        self.objects[MANIFEST]=canonical(self.signed)
        with self.assertRaises(ValueError):self.source.fetch()
    def test_bad_content_does_not_stage(self):
        self.objects[self.package]=self.raw[:-1]+bytes([self.raw[-1]^1])
        with self.assertRaises(ValueError):self.source.stage(self.source.fetch())
        self.assertFalse((self.root/'app/versions').exists())
    def test_version_not_downgraded(self):
        (self.active/'version.json').write_text('{"version":"1.0.0"}')
        self.assertIsNone(self.source.fetch())

if __name__=='__main__':unittest.main()
