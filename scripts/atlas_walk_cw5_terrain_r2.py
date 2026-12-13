"""Durable immutable snapshots of the CW5 terrain SQLite cache on private R2.
No public URLs, no expiry-dependent GitHub cache as source of truth.
Use explicit SHA256 snapshot IDs; never overwrite a mutable latest pointer.
"""
import argparse,hashlib,json,os,pathlib,re,sqlite3,tempfile
from atlas_walk_cw5_terrain_cache import TerrainCache,MODEL,key
PREFIX="sources/terrain/cw5/v1/"
def sha(path):
    with open(path,"rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def validate(path):
    with sqlite3.connect(pathlib.Path(path).resolve().as_uri()+"?mode=ro",uri=True) as db:
        if db.execute("PRAGMA quick_check").fetchall()!=[("ok",)]:raise ValueError("Invalid SQLite snapshot")
        rows=db.execute("SELECT COUNT(*) FROM terrain WHERE model=?",(MODEL,)).fetchone()[0]
        if db.execute("SELECT COUNT(*) FROM terrain WHERE z<=-9999 OR z IS NULL").fetchone()[0]:raise ValueError("Invalid terrain values")
    return rows
def client():
    import boto3
    from botocore.config import Config
    return boto3.client("s3",endpoint_url=os.environ["R2_ENDPOINT"],region_name="auto",config=Config(signature_version="s3v4",s3={"addressing_style":"path"},retries={"mode":"standard","total_max_attempts":4},request_checksum_calculation="when_required",response_checksum_validation="when_required"))
def obj(digest):
    if not re.fullmatch(r"[a-f0-9]{64}",digest):raise ValueError("Invalid snapshot digest")
    return PREFIX+digest+".sqlite"
def upload(path):
    count=validate(path);digest=sha(path);s3=client();bucket=os.environ["R2_BUCKET"]
    # Unique content-addressed key; conditional create prevents replacement.
    from botocore.exceptions import ClientError
    try:
        with open(path,"rb") as f:s3.put_object(Bucket=bucket,Key=obj(digest),Body=f,IfNoneMatch="*",Metadata={"sha256":digest,"model":MODEL})
    except ClientError as e:
        if e.response["ResponseMetadata"]["HTTPStatusCode"]!=412:raise
    # Verify actual remote bytes, not just metadata.
    with tempfile.TemporaryDirectory() as d:
        restore(digest,pathlib.Path(d)/"verify.sqlite")
    return {"sha256":digest,"key":obj(digest),"rows":count,"bytes":path.stat().st_size,"model":MODEL}
def restore(digest,path):
    path=pathlib.Path(path)
    if path.exists():raise ValueError("Refusing to overwrite local cache")
    s3=client();tmp=path.with_suffix(".download")
    try:
        s3.download_file(os.environ["R2_BUCKET"],obj(digest),str(tmp))
        if sha(tmp)!=digest:raise ValueError("Remote terrain digest mismatch")
        count=validate(tmp);tmp.replace(path);return count
    finally:
        if tmp.exists():tmp.unlink()
def seed(path,source):
    from math import isfinite
    data=json.loads(source.read_text())
    c=TerrainCache(path)
    try:
        with c.db:
            for ident,row in data.items():
                points=row["queries"];values=row["elevations"]
                assert len(points)==len(values)
                for p,z in zip(points,values):
                    if isinstance(z,(int,float)) and isfinite(z) and z>-9999:
                        c.db.execute("INSERT OR IGNORE INTO terrain VALUES (?,?,?,?)",(MODEL,*key(p),z))
    finally:c.close()
    return validate(path)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("command",choices=["seed","upload","restore"]);p.add_argument("--db",required=True,type=pathlib.Path);p.add_argument("--source",type=pathlib.Path);p.add_argument("--sha");a=p.parse_args()
    if a.command=="seed":print("CW5_TERRAIN_SEED_ROWS",seed(a.db,a.source))
    elif a.command=="upload":print("CW5_TERRAIN_SNAPSHOT",json.dumps(upload(a.db)))
    else:print("CW5_TERRAIN_RESTORED",restore(a.sha,a.db))
