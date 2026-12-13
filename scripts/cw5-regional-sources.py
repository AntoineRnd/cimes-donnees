"""Reusable regional OSM sources; private build inputs, not public CW5 packs."""
import argparse,hashlib,json,math,os,pathlib,re,subprocess
from atlas_walk_cw5_terrain_r2 import client,sha
from botocore.exceptions import ClientError
PREFIX="sources/osm/cw5-regions/v1/"
MARGIN=15000
def region_plan(plan):
    groups={}
    for shard,owners in sorted(plan["shards"].items()):
        y,x=map(int,shard[1:].split("_"))
        # group four adjacent half-degree shards per axis (2 degrees).
        ident=f"r{y//4}_{x//4}"
        groups.setdefault(ident,[]).append(shard)
    regions={}
    for ident,shards in sorted(groups.items()):
        owners=[tuple(map(int,o[1:].split("_"))) for s in shards for o in plan["shards"][s]]
        south=min(y/4 for y,x in owners);west=min(x/4 for y,x in owners)
        north=max((y+1)/4 for y,x in owners);east=max((x+1)/4 for y,x in owners)
        # Conservative rectangle: use 110km per latitude degree and maximum latitude.
        dy=MARGIN/110000;dx=MARGIN/(110000*math.cos(math.radians(max(abs(south-dy),abs(north+dy)))))
        regions[ident]={"bbox":[west-dx,south-dy,east+dx,north+dy],"shards":shards}
    assert sorted(s for v in regions.values() for s in v["shards"])==sorted(plan["shards"])
    return regions
def verify(s3,bucket,key,digest,size):
    response=s3.get_object(Bucket=bucket,Key=key);h=hashlib.sha256();n=0
    body=response["Body"]
    try:
        for chunk in body.iter_chunks(chunk_size=1024*1024):h.update(chunk);n+=len(chunk)
    finally:body.close()
    assert n==size and h.hexdigest()==digest,"Remote regional source mismatch"
def put(s3,bucket,key,path,digest):
    try:
        with path.open("rb") as f:s3.put_object(Bucket=bucket,Key=key,Body=f,ContentLength=path.stat().st_size,IfNoneMatch="*",Metadata={"sha256":digest})
    except ClientError as e:
        if e.response["ResponseMetadata"]["HTTPStatusCode"]!=412:raise
    verify(s3,bucket,key,digest,path.stat().st_size)
def run(a):
    plan=json.loads(a.plan.read_text());source_sha=plan["sourceSha256"]
    assert re.fullmatch(r"[a-f0-9]{64}",source_sha) and sha(a.source)==source_sha
    regions=region_plan(plan);a.out.mkdir(parents=True,exist_ok=True)
    s3=client();bucket=os.environ["R2_BUCKET"]
    rows={};items=list(regions.items())
    print("CW5_REGION_PLAN",json.dumps({"regions":len(items),"shards":len(plan["shards"]),"marginMeters":MARGIN,"batchSize":a.batch_size}),flush=True)
    # Bounded batches, same national file on same runner. Do not retain all outputs on disk.
    for i in range(0,len(items),a.batch_size):
        batch=items[i:i+a.batch_size]
        config={"directory":str(a.out.resolve()),"extracts":[{"output":ident+".osm.pbf","bbox":row["bbox"]} for ident,row in batch]}
        cfg=a.out/"extract-config.json";cfg.write_text(json.dumps(config))
        subprocess.run(["/usr/bin/time","-v","osmium","extract","-c",str(cfg),"-s","complete_ways","--overwrite",str(a.source)],check=True)
        for ident,row in batch:
            path=a.out/(ident+".osm.pbf")
            subprocess.run(["osmium","check-refs",str(path)],check=True)
            digest=sha(path);key=PREFIX+source_sha+"/"+ident+"/"+digest+".osm.pbf"
            put(s3,bucket,key,path,digest)
            rows[ident]={**row,"key":key,"sha256":digest,"bytes":path.stat().st_size}
            print("CW5_REGION_VERIFIED",json.dumps({"region":ident,"bytes":path.stat().st_size,"sha256":digest}),flush=True)
            path.unlink()
    assert set(rows)==set(regions)
    result={"schema":1,"status":"regional-source-inputs-not-certified","sourceSha256":source_sha,"planSha256":sha(a.plan),"marginMeters":MARGIN,"strategy":"complete_ways","regions":rows}
    f=a.out/"regional-sources.json";f.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    digest=sha(f);key=PREFIX+source_sha+"/manifests/"+digest+".json"
    put(s3,bucket,key,f,digest)
    print("CW5_REGIONAL_SOURCES",json.dumps({"sha256":digest,"key":key,"regions":len(rows),"bytes":sum(r["bytes"] for r in rows.values())}),flush=True)
def restore(a):
    manifest=json.loads(a.manifest.read_text())
    assert sha(a.manifest)==a.manifest_sha and manifest["status"]=="regional-source-inputs-not-certified"
    rows=[r for r in manifest["regions"].values() if a.shard in r["shards"]];assert len(rows)==1
    r=rows[0];assert r["key"].startswith(PREFIX+manifest["sourceSha256"]+"/") and r["key"].endswith("/"+r["sha256"]+".osm.pbf")
    assert not a.target.exists()
    client().download_file(os.environ["R2_BUCKET"],r["key"],str(a.target))
    assert a.target.stat().st_size==r["bytes"] and sha(a.target)==r["sha256"]
    print("CW5_REGION_RESTORED",json.dumps({"shard":a.shard,"sha256":r["sha256"],"nationalSourceSha256":manifest["sourceSha256"],"bytes":r["bytes"]}))
if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="cmd",required=True)
    f=sub.add_parser("build")
    for arg in ("plan","source","out"):f.add_argument("--"+arg,type=pathlib.Path,required=True)
    f.add_argument("--batch-size",type=int,choices=[1,2],default=2)
    f=sub.add_parser("restore")
    for arg in ("manifest","target"):f.add_argument("--"+arg,type=pathlib.Path,required=True)
    for arg in ("manifest-sha","shard"):f.add_argument("--"+arg,required=True)
    a=p.parse_args()
    if a.cmd=="build":run(a)
    else:restore(a)
