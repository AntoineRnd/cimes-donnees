"""Offline GLO30 comparison only: never write into IGN cache or certify access."""
import argparse,collections,hashlib,json,math,pathlib,sqlite3,time,urllib.request
import numpy as np
import rasterio
from cw5_ign_post_benchmark import read_fixture,MODEL
from atlas_walk_cw5_terrain_r2 import sha,validate
BASE="https://copernicus-dem-30m.s3.amazonaws.com/"
MODEL_NEW="Copernicus:WorldDEM30:EGM2008:nearest-v1"
NOTICE="Produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved."
DISCLAIMER="The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30."
def tile_name(lat,lon):
    a,b=math.floor(lat),math.floor(lon)
    return f"Copernicus_DSM_COG_10_{'N' if a>=0 else 'S'}{abs(a):02d}_00_{'E' if b>=0 else 'W'}{abs(b):03d}_00_DEM"
def metrics(ref,values):
    mask=np.isfinite(values);d=values[mask]-ref[mask];a=np.abs(d)
    row={"total":int(len(ref)),"covered":int(mask.sum()),"missing":int((~mask).sum())}
    if len(d):row.update(medianAbsolute=float(np.median(a)),medianSigned=float(np.median(d)),p90=float(np.quantile(a,.9)),p95=float(np.quantile(a,.95)),p99=float(np.quantile(a,.99)),maxAbsolute=float(a.max()),over5m=int((a>5).sum()),over20m=int((a>20).sum()),over50m=int((a>50).sum()))
    return row
def download(name,root):
    p=root/(name+".tif");url=BASE+name+"/"+p.name
    started=time.monotonic();h=hashlib.sha256();n=0
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CIMES-GLO30-validation/1.0"}),timeout=90) as r,p.open("wb") as f:
        length=int(r.headers.get("Content-Length","0"))
        assert length<=100_000_000
        while True:
            b=r.read(1024*1024)
            if not b:break
            n+=len(b);assert n<=100_000_000
            f.write(b);h.update(b)
        assert n>0 and (not length or n==length)
        meta={"tile":name,"url":url,"sha256":h.hexdigest(),"bytes":n,"etag":r.headers.get("ETag"),"lastModified":r.headers.get("Last-Modified"),"seconds":round(time.monotonic()-started,3)}
    return p,meta
def main(a):
    a.out.mkdir(parents=True,exist_ok=True);a.work.mkdir(parents=True,exist_ok=True)
    pts,z=read_fixture(a.root,a.cache)
    points={};groups={}
    def add(label,rows):
        keys=[]
        for lat,lon,v in rows:
            k=(lat,lon)
            if k in points:assert points[k]==v,"Conflicting reference altitude"
            points[k]=v;keys.append(k)
        groups[label]=keys
    add("pilot-Grenoble",[(round(p[0]*1e7),round(p[1]*1e7),v) for p,v in zip(pts[:500],z[:500])])
    add("pilot-Voves",[(round(p[0]*1e7),round(p[1]*1e7),v) for p,v in zip(pts[500:700],z[500:700])])
    add("pilot-Paris",[(round(p[0]*1e7),round(p[1]*1e7),v) for p,v in zip(pts[700:],z[700:])])
    for p in sorted(a.terrain.glob("CW5-national-terrain-*")):
        r=json.loads((p/"report.json").read_text());f=p/"terrain.sqlite"
        assert sha(f)==r["snapshot"]["sha256"] and validate(f)==r["snapshot"]["rows"]
        g=p.name.removeprefix("CW5-national-terrain-")
        demand=a.demand/("CW5-national-demand-"+g)/"demand.sqlite"
        assert sha(demand)==r["demandSha256"]
        with sqlite3.connect(f.resolve().as_uri()+"?mode=ro",uri=True) as db:
            db.execute("attach database ? as d",(str(demand),))
            rows=db.execute("select t.lat,t.lon,t.z from terrain t join d.demand d using(lat,lon) where t.model=?",(MODEL,)).fetchall()
        add(g,rows)
    assert len(groups)>=12,"Expected all nine existing terrain groups plus three pilots"
    keys=sorted(points);idx={k:i for i,k in enumerate(keys)}
    ref=np.array([points[k] for k in keys]);nearest=np.full(len(keys),np.nan);bilinear=nearest.copy()
    bins=collections.defaultdict(list)
    for i,(lat,lon) in enumerate(keys):bins[tile_name(lat/1e7,lon/1e7)].append(i)
    report={"status":"diagnostic-not-certified","referenceModel":MODEL,"candidateModel":MODEL_NEW,"credit":NOTICE,"disclaimer":DISCLAIMER,"tiles":[],"tileCount":len(bins),"uniqueReferenceCoordinates":len(keys),"groups":{k:len(v) for k,v in groups.items()}}
    def save(): (a.out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    save();start=time.monotonic()
    for name,ids in sorted(bins.items()):
        try:
            p,meta=download(name,a.work)
            with rasterio.open(p) as ds:
                assert ds.crs.to_epsg()==4326 and ds.count==1 and ds.transform.b==ds.transform.d==0
                data=ds.read(1,masked=True).astype("float64").filled(np.nan)
                for i in ids:
                    lat,lon=keys[i];x,y=lon/1e7,lat/1e7
                    r,c=ds.index(x,y)
                    if 0<=r<ds.height and 0<=c<ds.width:nearest[i]=data[r,c]
                    cf,rf=(~ds.transform)*(x,y);cf-=.5;rf-=.5;c0,r0=math.floor(cf),math.floor(rf)
                    if 0<=r0<ds.height-1 and 0<=c0<ds.width-1:
                        d=data[r0:r0+2,c0:c0+2];dx,dy=cf-c0,rf-r0
                        if np.isfinite(d).all():bilinear[i]=d[0,0]*(1-dx)*(1-dy)+d[0,1]*dx*(1-dy)+d[1,0]*(1-dx)*dy+d[1,1]*dx*dy
            p.unlink()
            meta["points"]=len(ids);report["tiles"].append(meta)
            print("CW5_GLO30_TILE",json.dumps(meta),flush=True)
        except Exception as e:
            row={"tile":name,"error":type(e).__name__+":"+str(e)[:200]};report["tiles"].append(row);print("CW5_GLO30_TILE_ERROR",json.dumps(row),flush=True)
        save()
    for v in (nearest,bilinear):v[v<=-9999]=np.nan
    report["comparison"]={}
    for method,vals in [("nearest",nearest),("bilinear",bilinear)]:
        row={"overall":metrics(ref,vals)}
        for g,ks in groups.items():
            ii=[idx[k] for k in ks];row[g]=metrics(ref[ii],vals[ii])
        report["comparison"][method]=row
        print("CW5_GLO30_COMPARISON",method,json.dumps(row),flush=True)
    report["elapsedSeconds"]=round(time.monotonic()-start,3)
    report["medianGateCandidates"]=[m for m,r in report["comparison"].items() if r["overall"]["missing"]==0 and r["overall"].get("medianAbsolute",999)<5]
    report["status"]="comparison-measured-not-certified"
    report["accessibilityProofGatePending"]=True
    report["verticalDatumReviewPending"]=True
    save();print("CW5_GLO30_GATE",json.dumps({k:v for k,v in report.items() if k not in ("tiles","comparison","credit","disclaimer")}),flush=True)
    assert report["medianGateCandidates"],"No fully covered candidate below 5m median absolute error"
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for n in ("root","cache","terrain","demand","out","work"):p.add_argument("--"+n,type=pathlib.Path,required=True)
    main(p.parse_args())
