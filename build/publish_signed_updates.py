"""Release operator: upload a signed runtime only. Never uploads a backup or config."""
import argparse,base64,hashlib,io,json,os,sys,zipfile
from contextlib import closing
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from launcher_engine import runtime_allowed
from signed_updates import canonical,KEY_PATH,PREFIX,MANIFEST,MAX_PACKAGE,public_bytes,release_meta,version
from cloud_backup import validated_endpoint

def package(source,private):
    src=Path(source)
    pin=private.public_key().public_bytes_raw().hex()+'\n'
    archive=io.BytesIO()
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(src.rglob('*')):
            if not f.is_file() or f.is_symlink():continue
            rel=f.relative_to(src).as_posix()
            if rel!=KEY_PATH and runtime_allowed(rel):
                z.write(f,rel)
        z.writestr(KEY_PATH,pin)
    raw=archive.getvalue()
    if len(raw)>MAX_PACKAGE:raise ValueError('Пакет перевищує ліміт')
    digest=hashlib.sha256(raw).hexdigest()
    m={'product':'Strider','sha256':digest,'size':len(raw),'version':json.loads((src/'version.json').read_text(encoding='utf-8'))['version']}
    return raw,{'release':m,'signature':base64.b64encode(private.sign(canonical(m))).decode('ascii')},pin

def publish(s3,bucket,raw,signed,pin):
    from botocore.exceptions import ClientError
    m=release_meta(signed,public_bytes(pin))
    try:
        with closing(s3.get_object(Bucket=bucket,Key=MANIFEST)['Body']) as f:
            old=release_meta(json.loads(f.read(16385)),public_bytes(pin))
    except ClientError as e:
        if e.response['Error']['Code'] not in ('NoSuchKey','404','NotFound'):raise
    else:
        if version(m['version'])<=version(old['version']):raise ValueError('Потрібна суворо новіша версія')
    key=PREFIX+'packages/'+m['sha256']+'.zip'
    s3.put_object(Bucket=bucket,Key=key,Body=raw,ContentType='application/zip')
    with closing(s3.get_object(Bucket=bucket,Key=key)['Body']) as f:
        if hashlib.sha256(f.read(m['size']+1)).hexdigest()!=m['sha256']:raise ValueError('Не пройшла перевірка завантаження')
    s3.put_object(Bucket=bucket,Key=MANIFEST,Body=canonical(signed),ContentType='application/json',CacheControl='no-store')
    print('Published signed Strider update:',m['version'])

def main():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    a=argparse.ArgumentParser()
    a.add_argument('--publish',action='store_true')
    a.add_argument('--output',type=Path,required=True)
    args=a.parse_args()
    private=Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ['STRIDER_UPDATE_SIGNING_KEY'],validate=True))
    raw,signed,pin=package(ROOT,private)
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'update.zip').write_bytes(raw)
    (args.output/'stable.json').write_bytes(canonical(signed))
    (args.output/'update-key.txt').write_text(pin,encoding='ascii')
    if args.publish:
        import boto3
        from botocore.config import Config
        bucket='strider-backups'
        endpoint=validated_endpoint({'endpoint_url':os.environ['STRIDER_R2_ENDPOINT'],'bucket':bucket})
        publish(boto3.client('s3',endpoint_url=endpoint,region_name='auto',config=Config(signature_version='s3v4')),bucket,raw,signed,pin)

if __name__=='__main__':main()
