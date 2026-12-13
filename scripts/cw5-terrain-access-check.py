"""Read-only check of the construction cache boundary. No signed URL is printed."""
import argparse,json,os,urllib.request,urllib.error
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import ClientError
import boto3
from atlas_walk_cw5_terrain_r2 import obj,client
def main():
    p=argparse.ArgumentParser();p.add_argument("--sha",required=True);p.add_argument("--host",required=True);a=p.parse_args()
    key=obj(a.sha);bucket=os.environ["R2_BUCKET"]
    signed=client();assert signed.head_object(Bucket=bucket,Key=key)["Metadata"]["sha256"]==a.sha
    unsigned=boto3.client("s3",endpoint_url=os.environ["R2_ENDPOINT"],region_name="auto",config=Config(signature_version=UNSIGNED,s3={"addressing_style":"path"}))
    try:
        unsigned.head_object(Bucket=bucket,Key=key)
    except ClientError as e:
        assert e.response["ResponseMetadata"]["HTTPStatusCode"] in (401,403,404), "Unexpected unsigned response"
        print("CW5_TERRAIN_UNSIGNED_DENIED",e.response["ResponseMetadata"]["HTTPStatusCode"])
    else:raise AssertionError("Construction cache exposed anonymously")
    for path in ("/"+key,"/cw5/"+key):
        try:
            with urllib.request.urlopen(urllib.request.Request(a.host+path,method="HEAD"),timeout=25) as r:
                raise AssertionError("Worker accepted non-public prefix: "+str(r.status))
        except urllib.error.HTTPError as e:
            assert e.code in (400,401,403,404,405), "Unexpected worker response"
            print("CW5_TERRAIN_WORKER_DENIED",e.code)
    print("CW5_TERRAIN_ACCESS_CHECK",json.dumps({"signed":"ok","anonymousS3":"denied","workerPaths":"denied","note":"Bucket public dev URL/custom domains and lifecycle settings require control-plane confirmation"}))
if __name__=="__main__":main()
