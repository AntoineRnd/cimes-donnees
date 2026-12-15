"""Read-only storage inventory. Never upload, delete, or change configuration."""
import collections,json,os,pathlib,re,datetime
import boto3
from botocore.config import Config
BUCKET="cimes-atlas"
ENDPOINT="https://88fdaec0ab59e4d1dfad74dde4dd646c.r2.cloudflarestorage.com"

assert os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_SECRET_ACCESS_KEY")
s3=boto3.client("s3",endpoint_url=ENDPOINT,region_name="auto",config=Config(signature_version="s3v4",s3={"addressing_style":"path"},connect_timeout=15,read_timeout=90,retries={"mode":"standard","total_max_attempts":4}))
groups=collections.defaultdict(lambda:{"objects":0,"bytes":0,"index":False,"latest":""})
for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET):
    for row in page.get("Contents",[]):
        parts=row["Key"].split("/")
        # Report version-level CW5 groups, other namespaces at first level only.
        group="/".join(parts[:2])+"/" if len(parts)>2 and parts[0]=="cw5" and re.fullmatch(r"[a-f0-9]{64}",parts[1]) else parts[0]+"/" if len(parts)>1 else "(root objects)"
        g=groups[group];g["objects"]+=1;g["bytes"]+=row["Size"];g["index"]|=row["Key"]==group+"index.json";g["latest"]=max(g["latest"],row["LastModified"].isoformat())
result={"status":"read-only-no-deletion","bytes":sum(g["bytes"] for g in groups.values()),"objects":sum(g["objects"] for g in groups.values()),"groups":[{"prefix":k,**v} for k,v in sorted(groups.items(),key=lambda x:-x[1]["bytes"])]}
for g in result["groups"]:print("CW5_R2_GROUP",json.dumps(g),flush=True)
print("CW5_R2_TOTAL",json.dumps({k:v for k,v in result.items() if k!="groups"}),flush=True)
p=pathlib.Path("/tmp/r2-inventory/report.json");p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(result,indent=2))
