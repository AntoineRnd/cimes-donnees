"""Conservative IGN POST pilot for the exact existing CW5 terrain model.
No live publishing, no national API storm, no substitutions for missing data."""
import argparse,collections,json,math,pathlib,sqlite3,time,urllib.error,urllib.parse,urllib.request
from atlas_walk_cw5_terrain_cache import MODEL
from atlas_walk_cw5_terrain_r2 import sha,validate
URL="https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevation.json"
SEED="4d160678966fbd09ac091fc43435cfb319e27e69658c3800a5a83d913bc5b34d"
DEMANDS={"g90_11":("320b22e39d52ec63350f1ea3bc88e7d15e98c0e28fddef46a27a4127df58ab07",500),
         "g96_3":("cfbdf32f21d691bdee43b3faccb4ffecb791298609c18567c6a9ead0f843495d",200),
         "g97_4":("0115cd043bdb0e14ed951da2dcb0d11b16f3068181b1a067b4ae7ec9b48591dc",300)}
class IGN:
    def __init__(self):
        self.last=0;self.calls=0;self.errors=collections.Counter()
    def request(self,points,method):
        assert points and len(points)<=1000 and method in ("GET","POST")
        params={"lon":"|".join(str(round(p[1],7)) for p in points),"lat":"|".join(str(round(p[0],7)) for p in points),"resource":"ign_rge_alti_wld","delimiter":"|","zonly":"false"}
        headers={"Accept":"application/json","User-Agent":"CIMES-CW5-bounded-terrain-pilot/1.0"}
        for attempt in range(2):
            # One request per second maximum on this single pilot; no parallel bursts.
            time.sleep(max(0,1.1-(time.monotonic()-self.last)))
            self.last=time.monotonic();self.calls+=1
            if method=="POST":
                req=urllib.request.Request(URL,data=json.dumps(params).encode(),headers={**headers,"Content-Type":"application/json"},method="POST")
            else:
                req=urllib.request.Request(URL+"?"+urllib.parse.urlencode(params),headers=headers)
            try:
                with urllib.request.urlopen(req,timeout=45) as response:
                    rows=json.load(response)["elevations"]
                assert isinstance(rows,list) and len(rows)==len(points),"response length"
                values=[]
                for p,row in zip(points,rows):
                    lat,lon,z=row["lat"],row["lon"],row["z"]
                    assert all(isinstance(v,(int,float)) and math.isfinite(v) for v in (lat,lon))
                    assert abs(lat-p[0])<=1e-5 and abs(lon-p[1])<=1e-5,"response coordinate"
                    values.append(float(z) if isinstance(z,(int,float)) and math.isfinite(z) and z>-9999 else None)
                return values
            except urllib.error.HTTPError as e:
                self.errors[str(e.code)]+=1
                if e.code not in (429,500,502,503,504) or attempt:raise
                try:delay=max(10,float(e.headers.get("Retry-After","10")))
                except ValueError:delay=60
                if delay>120:raise
                time.sleep(delay)
            except (TimeoutError,urllib.error.URLError):
                self.errors["transport"]+=1
                if attempt:raise
                time.sleep(10)
        raise RuntimeError("request exhausted")
def read_fixture(root,cache):
    assert sha(cache)==SEED and validate(cache)==18478
    coords=[];expected=[]
    with sqlite3.connect(cache.resolve().as_uri()+"?mode=ro",uri=True) as db:
        for shard,(digest,n) in DEMANDS.items():
            f=root/f"CW5-national-shard-pilot-{shard}-not-certified"/"demand.sqlite"
            assert sha(f)==digest
            db.execute("ATTACH DATABASE ? AS demanddb",(str(f),))
            rows=db.execute("SELECT d.lat,d.lon,t.z FROM demanddb.demand d JOIN terrain t ON d.lat=t.lat AND d.lon=t.lon AND t.model=? ORDER BY d.lat,d.lon",(MODEL,)).fetchall()
            db.execute("DETACH DATABASE demanddb")
            assert len(rows)>=n,(shard,len(rows),n)
            for i in range(n):
                lat,lon,z=rows[i*(len(rows)-1)//max(1,n-1)]
                coords.append([lat/1e7,lon/1e7]);expected.append(z)
    assert len(coords)==len(expected)==1000 and len({tuple(p) for p in coords})==1000
    return coords,expected
def comparison(values,expected):
    diffs=[abs(a-b) for a,b in zip(values,expected) if a is not None and b is not None]
    assert len(values)==len(expected)
    return {"count":len(values),"missing":sum(v is None for v in values),"different":sum(a!=b for a,b in zip(values,expected)),"maxAbsoluteDifference":max(diffs,default=None)}
def main(root,cache,out):
    points,expected=read_fixture(root,cache);ign=IGN()
    out.mkdir(parents=True,exist_ok=True)
    report={"status":"pilot-running-not-certified","model":MODEL,"cacheSha256":SEED,"points":len(points),"tests":[]}
    def save():
        (out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    save()
    # Full same-coordinate baseline and candidate comparisons; count every request.
    for method,size in [("GET",15),("POST",200),("POST",500),("POST",1000)]:
        before=ign.calls;started=time.monotonic();values=[];errors=None
        try:
            for i in range(0,len(points),size):
                values+=ign.request(points[i:i+size],method)
        except Exception as e:
            errors=type(e).__name__+":"+str(e)[:160]
        elapsed=time.monotonic()-started
        row={"method":method,"batch":size,"requests":ign.calls-before,"seconds":round(elapsed,3),"error":errors,"complete":len(values)==len(points),"comparison":comparison(values,expected[:len(values)])}
        report["tests"].append(row);save()
        print("CW5_IGN_BATCH_BENCH",json.dumps(row),flush=True)
        if method=="GET" and (errors or row["comparison"]["different"]):raise RuntimeError("Reference GET does not match frozen cache; do not mix acquisitions")
        if ign.errors.get("429"):raise RuntimeError("Rate limiting observed; stop pilot rather than increase load")
    base=report["tests"][0]
    candidates=[r for r in report["tests"][1:] if r["complete"] and not r["error"] and r["comparison"]["different"]==0 and r["comparison"]["missing"]==0 and r["seconds"]<base["seconds"]]
    report["httpErrors"]=dict(ign.errors)
    report["selected"]=min(candidates,key=lambda r:r["seconds"]) if candidates else None
    report["status"]="batch-parity-passed-not-national" if candidates else "no-qualified-acceleration"
    if candidates:report["speedup"]=round(base["seconds"]/report["selected"]["seconds"],2)
    save();print("CW5_IGN_BATCH_GATE",json.dumps(report),flush=True)
    assert candidates,"No faster exact-parity POST size"
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=pathlib.Path,required=True);p.add_argument("--cache",type=pathlib.Path,required=True);p.add_argument("--out",type=pathlib.Path,required=True);a=p.parse_args()
    main(a.root,a.cache,a.out)
