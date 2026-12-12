"""Upload only the qualified immutable CW5 candidate. No deletes or activation."""
import argparse, concurrent.futures, contextlib, hashlib, json, os, pathlib, re, urllib.request, urllib.error
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from atlas_walk_cw5_stage_release import sha, check_pack

VERSION="938702c1253b472fb5dbbf45b44630435c0f2ddcc32d1f4079a55c8b4016432e"
ROOT="036b56a075356caf8b38ad12c37296d1d477c8497b5165afdfd1a110a0fa613c"
BUCKET="cimes-atlas"
PREFIX="cw5/"+VERSION+"/"
ENDPOINT="https://88fdaec0ab59e4d1dfad74dde4dd646c.r2.cloudflarestorage.com"
HOST="https://cimes-atlas.examen-apps-support-88f.workers.dev"
def local_inventory(root):
    assert sha(root/"index.json")==ROOT
    index=json.loads((root/"index.json").read_text())
    assert index["status"]=="staged-not-live" and index["schema"]==5 and index["missing_inventory_count"]==0
    assert len(index["packs"])==1594 and len(set(index["empty"]))==136 and not set(index["empty"])&set(index["packs"])
    expected={"index.json":ROOT}
    for ident,row in index["packs"].items():
        assert re.fullmatch(r"s-?\d{1,4}_-?\d{1,4}",ident)
        side=root/(ident+".json")
        assert side.stat().st_size==row["manifest_bytes"] and sha(side)==row["manifest_sha256"]
        manifest=json.loads(side.read_text())
        assert manifest["id"]==ident and manifest["file"]==ident+".cwp"
        assert all(manifest[k]==row[k] for k in ("bytes","header_bytes","sha256","header_sha256"))
        assert manifest["source_sha256"]==index["source_sha256"] and manifest["catalogue_commit"]==index["catalogue_commit"]
        check_pack(root/(ident+".cwp"),manifest)
        expected[ident+".json"]=row["manifest_sha256"]
        expected[ident+".cwp"]=row["sha256"]
    assert {p.name for p in root.iterdir()}==set(expected)
    assert len(expected)==3189 and sum((root/n).stat().st_size for n in expected)==2243929082
    return index,expected

def request(url,headers=None):
    req=urllib.request.Request(url,headers={"User-Agent":"CIMES-Atlas-Verification/1.1","Accept":"*/*",**(headers or {})})
    try:
        with urllib.request.urlopen(req,timeout=30) as r:
            return r.status,r.headers,r.read(24000001)
    except urllib.error.HTTPError as e:
        print("Public HTTP check:",e.code,"server:",e.headers.get("Server"),"cf-ray:",e.headers.get("CF-Ray"),"cf-mitigated:",e.headers.get("cf-mitigated"),flush=True)
        raise

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--release",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args()
    root=a.release/"cw5"/VERSION
    index,expected=local_inventory(root)
    print("Local inventory and all checksums verified: 3189 objects.",flush=True)
    assert os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_SECRET_ACCESS_KEY"),"Missing R2 secrets"
    s3=boto3.client("s3",endpoint_url=ENDPOINT,region_name="auto",config=Config(signature_version="s3v4",s3={"addressing_style":"path"},request_checksum_calculation="when_required",response_checksum_validation="when_required",max_pool_connections=10,retries={"mode":"standard","total_max_attempts":4},connect_timeout=15,read_timeout=90))
    existing={}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET):
        for row in page.get("Contents",[]):
            key=row["Key"]
            assert key.startswith(PREFIX) and key[len(PREFIX):] in expected,"Unexpected bucket object; refusing upload"
            existing[key[len(PREFIX):]]=row["Size"]
    assert len(existing)<=3189
    for name,size in existing.items():
        assert size==(root/name).stat().st_size,"Existing immutable object size mismatch"
    def verify(name):
        response=s3.get_object(Bucket=BUCKET,Key=PREFIX+name)
        with contextlib.closing(response["Body"]) as body:
            digest=hashlib.sha256()
            count=0
            for chunk in body.iter_chunks(chunk_size=1024*1024):
                digest.update(chunk);count+=len(chunk)
                assert count<=(root/name).stat().st_size
        assert digest.hexdigest()==expected[name] and count==(root/name).stat().st_size,"Remote object mismatch: "+name
    def upload(name):
        if name not in existing:
            try:
                with (root/name).open("rb") as f:
                    s3.put_object(Bucket=BUCKET,Key=PREFIX+name,Body=f,ContentLength=(root/name).stat().st_size,ContentType="application/json" if name.endswith(".json") else "application/octet-stream",IfNoneMatch="*")
            except ClientError as exc:
                if exc.response.get("ResponseMetadata",{}).get("HTTPStatusCode")!=412:
                    raise
        verify(name)
    # First verify any prior partial upload; no destructive overwrite.
    if "index.json" in existing:
        assert len(existing)==3189,"Index already exists with incomplete bucket"
    names=sorted(set(expected)-{"index.json"})
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for i,_ in enumerate(pool.map(upload,names),1):
            if i%100==0 or i==len(names):
                print("Verified remote payloads:",i,"/",len(names),flush=True)
    upload("index.json")
    print("Staged index verified and available; not certified/live.",flush=True)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    interim={"status":"r2-objects-verified-public-host-pending-not-live","version":VERSION,"index_sha256":ROOT,"bucket":BUCKET,"verified_objects":len(expected),"stored_bytes":2243929082,"certificate_12km":False,"app_enabled":False}
    a.out.write_text(json.dumps(interim,indent=2)+"\n")
    status,headers,body=request(HOST+"/")
    assert status==200 and body.strip()==b"CIMES Atlas - Worker OK","Unexpected Worker health response"
    base=HOST+"/"+PREFIX
    status,headers,data=request(base+"index.json",{"Origin":"capacitor://localhost"})
    assert status==200 and hashlib.sha256(data).hexdigest()==ROOT and headers.get("Access-Control-Allow-Origin")=="*"
    # Check exact public sidecar, header and link block through the Worker.
    checked=[]
    ids=sorted(index["packs"])
    for ident in [ids[0],ids[len(ids)//2],ids[-1]]:
        row=index["packs"][ident]
        status,headers,data=request(base+ident+".json",{"Origin":"capacitor://localhost"})
        assert status==200 and hashlib.sha256(data).hexdigest()==row["manifest_sha256"]
        side=json.loads(data)
        for offset,length,digest in [(0,row["header_bytes"],row["header_sha256"]),(row["header_bytes"]+side["blocks"]["links"]["offset"],side["blocks"]["links"]["bytes"],side["blocks"]["links"]["sha256"])]:
            end=offset+length-1
            status,headers,data=request(base+ident+".cwp",{"Range":f"bytes={offset}-{end}","Origin":"capacitor://localhost","Accept-Encoding":"identity"})
            assert status==206 and headers.get("Content-Range")==f"bytes {offset}-{end}/{row['bytes']}"
            assert headers.get("Content-Encoding","identity").lower()=="identity" and headers.get("Access-Control-Allow-Origin")=="*"
            assert len(data)==length and hashlib.sha256(data).hexdigest()==digest
        checked.append(ident)
    result={"status":"staged-host-verified-not-live","version":VERSION,"index_sha256":ROOT,"bucket":BUCKET,"host":HOST,"verified_objects":len(expected),"stored_bytes":2243929082,"public_range_checks":len(checked)*2,"checked_owners":checked,"certificate_12km":False,"app_enabled":False}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2),flush=True)

if __name__=="__main__":main()
