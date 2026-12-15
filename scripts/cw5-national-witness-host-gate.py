"""Verify the deployed allowlist and exact immutable HTTP payloads. Read only."""
import hashlib,json,pathlib,urllib.request,urllib.error
HOST="https://cimes-atlas.examen-apps-support-88f.workers.dev"
ROOT="c40695b91ae6ede63c03a86b3d1a92e4bccae7cc2ad439fb0e4a363f6892c6d8"
PREFIX="cw5/"+ROOT+"/"
OLD="938702c1253b472fb5dbbf45b44630435c0f2ddcc32d1f4079a55c8b4016432e"
OLD_SHA="036b56a075356caf8b38ad12c37296d1d477c8497b5165afdfd1a110a0fa613c"
def request(url,headers=None):
    req=urllib.request.Request(url,headers={"User-Agent":"CIMES-Atlas-Verification/1.1","Accept":"*/*",**(headers or {})})
    try:
        with urllib.request.urlopen(req,timeout=30) as r:
            return r.status,r.headers,r.read(24000001)
    except urllib.error.HTTPError as e:
        print("Public HTTP check:",e.code,"server:",e.headers.get("Server"),"cf-ray:",e.headers.get("CF-Ray"),"cf-mitigated:",e.headers.get("cf-mitigated"),flush=True)
        raise


def main():
    status,headers,body=request(HOST+"/")
    assert status==200 and body.strip()==b"CIMES Atlas - Worker OK","Unexpected Worker health response"
    base=HOST+"/"+PREFIX
    status,headers,data=request(base+"index.json",{"Origin":"capacitor://localhost"})
    assert status==200 and hashlib.sha256(data).hexdigest()==ROOT and headers.get("Access-Control-Allow-Origin")=="*"
    index=json.loads(data)
    assert len(index["packs"])==1594 and len(index["empty"])==136 and index["status"]=="local-qualification-not-live"
    assert max(r["bytes"] for r in index["packs"].values())<=24000000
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

    status,headers,data=request(HOST+"/cw5/"+OLD+"/index.json",{"Origin":"capacitor://localhost"})
    assert status==200 and hashlib.sha256(data).hexdigest()==OLD_SHA
    for target in ["/sources/osm/france-261201.osm.pbf","/cw5/"+("0"*64)+"/index.json","/"+PREFIX+"index.json?x=1","/"+PREFIX+ids[0]+".cwp"]:
        try:
            request(HOST+target)
        except urllib.error.HTTPError as e:
            assert e.code==(400 if target.endswith(".cwp") and target.startswith("/cw5/") else 404),(target,e.code)
        else:
            raise AssertionError("Unexpected allowed request: "+target)
    result={"status":"national-witness-host-verified-not-live","index_sha256":ROOT,"old_index_sha256":OLD_SHA,"packs":1594,"empty":136,"public_range_checks":len(checked)*2,"private_sources_blocked":True,"production_enabled":False}
    p=pathlib.Path("/tmp/host/report.json");p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(result,indent=2))
    print("CW5_NATIONAL_HOST_GATE",json.dumps(result),flush=True)
if __name__=="__main__":main()
