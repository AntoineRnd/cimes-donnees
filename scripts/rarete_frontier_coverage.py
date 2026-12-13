"""Verify geographic coverage of all potentially rewarded 10 km neighborhoods.
Reuse the successful comparator boxes; query only missing cells outside the
conservative interior of the frozen French commune geometry. No deployment.
"""
import argparse,collections,json,math,pathlib,time,urllib.request,urllib.parse
import numpy as np
from scipy.spatial import cKDTree
from shapely import union_all
from shapely.geometry import box
from shapely.prepared import prep
from rarete_atlas_staging import load,write,global_geometry
from rarete_identity_isolation_sensitivity import xyz
from rarete_massif_border_pilot import ele

R=6371.0
def extent(p,r=10):
    y,x=p["lat"],p["lon"];dy=math.degrees(r/R)
    dx=math.degrees(math.asin(math.sin(r/R)/math.cos(math.radians(y))))
    return box(x-dx,y-dy,x+dx,y+dy)
def cells(g,step=.5):
    x0,y0,x1,y1=g.bounds
    return {(iy*step,ix*step,(iy+1)*step,(ix+1)*step)
        for iy in range(math.floor(y0/step),math.floor(y1/step)+1)
        for ix in range(math.floor(x0/step),math.floor(x1/step)+1)}
def polygon(b):
    return box(b[1],b[0],b[3],b[2])
def fetch(batch):
    q='[out:json][timeout:120];('+''.join('node["natural"="peak"]["name"]('+','.join(map(str,b))+');' for b in batch)+');out body;'
    req=urllib.request.Request("https://overpass-api.de/api/interpreter",data=urllib.parse.urlencode({"data":q}).encode(),headers={"User-Agent":"CIMES-public-catalogue-audit/1.0"})
    for i in range(3):
        try:
            with urllib.request.urlopen(req,timeout=150) as f:d=json.load(f)
            if d.get("remark") or not isinstance(d.get("elements"),list):raise ValueError(str(d.get("remark")))
            return d
        except Exception:
            if i==2:raise
            time.sleep(20*(i+1))
def main():
    a=argparse.ArgumentParser()
    for arg in ("source","isolation","cached-border","out"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=a.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    def read(p):return json.loads(p.read_text())
    source,_,_,conflicts=load(a.source);assert not conflicts
    rows=read(a.isolation/"dominance-cache.json")
    old=read(a.cached_border/"report.json");assert old["massifMappingValid"] and not old["failedBoxes"]
    external=read(a.cached_border/"border-comparators.json")
    assert len(external)==old["externalComparators"]
    # A rectangle enclosing the spherical 10 km disk is a conservative test.
    # Erode the French land geometry by ~0.7-1.1km before treating it as interior,
    # to avoid relying on precise simplified boundaries or coastline.
    _,shapes,_=global_geometry(a.source)
    land=union_all(shapes).buffer(-.01)
    assert not land.is_empty
    cached=union_all([polygon(v["bbox"]) for v in old["borderBoxes"].values()])
    covered=prep(union_all([land,cached]))
    keys=sorted(k for k,r in rows.items() if r["status"]=="ok" and r["variants"]["iso10_2km_250m"]["bonus"]>0)
    assert keys
    missing=set();uncovered=[]
    for k in keys:
        g=extent(source[k])
        if covered.covers(g):continue
        uncovered.append(k)
        missing.update(cells(g))
    missing=sorted(b for b in missing if not covered.covers(polygon(b)))
    print("CIMES_FRONTIER_PLAN",json.dumps({"bonusCandidates":len(keys),"uncoveredCandidates":len(uncovered),"extraCells":len(missing),"cells":missing},ensure_ascii=False),flush=True)
    fetched=[];failed=[]
    for i in range(0,len(missing),8):
        batch=missing[i:i+8]
        try:
            d=fetch(batch)
            for e in d["elements"]:
                ident="n"+str(e["id"])
                if ident in rows:continue
                tags=e.get("tags",{})
                external[ident]={"id":ident,"n":tags.get("name"),"lat":e["lat"],"lon":e["lon"],"ele":ele(tags.get("ele"))}
            fetched.extend(batch)
            print("CIMES_FRONTIER_FETCH",json.dumps({"cells":batch,"nodes":len(d["elements"]),"timestamp":d.get("osm3s",{}).get("timestamp_osm_base")}),flush=True)
        except Exception as e:
            failed.append({"cells":batch,"error":str(e)[:200]})
        write(a.out/"border-comparators.json",external)
        time.sleep(2)
    allcoverage=prep(union_all([land,cached]+[polygon(b) for b in fetched]))
    gaps=[k for k in keys if not allcoverage.covers(extent(source[k]))]
    # Compare every candidate with all recovered external nodes. Missing
    # altitudes block the appropriate radius rather than imply dominance.
    tree=cKDTree(np.array([xyz(source[k]) for k in keys]));radius={r:2*math.sin(r/R/2) for r in (3,6,10)}
    by=collections.defaultdict(lambda:{kind+str(r):[] for kind in ("higher","unknown") for r in radius})
    for e in external.values():
        v=xyz(e)
        for i in tree.query_ball_point(v,radius[10]):
            k=keys[i];z=rows[k]["elevation"]
            kind="unknown" if e["ele"] is None else "higher" if e["ele"]>z else None
            if kind is None:continue
            d=float(np.linalg.norm(tree.data[i]-v))
            for r,chord in radius.items():
                if d<=chord:by[k][kind+str(r)].append({"id":e["id"],"name":e["n"],"ele":e["ele"]})
    impact=[]
    for k,c in by.items():
        prev=rows[k]["dominance10Bonus"]
        new=0 if c["higher3"] or c["unknown3"] else min(prev,.5) if c["higher6"] or c["unknown6"] else min(prev,1) if c["higher10"] or c["unknown10"] else prev
        if new<prev:impact.append({"id":k,"name":source[k]["n"],"oldDominance":prev,"conservativeDominance":new,**c})
    report={**old,"status":"geographic-coverage-audit-not-live","externalComparators":len(external),"missingComparatorElevation":sum(e["ele"] is None for e in external.values()),"affectedDominance":len(impact),"coverageCertified":not gaps and not failed,"coverageScope":"Every 10 km disk with a proposed positive bonus, bounded conservatively against eroded frozen French geometry and successful OSM query rectangles; not a certification of OSM completeness or exact snapshot parity.","bonusCandidates":len(keys),"additionalCells":len(missing),"fetchedCells":len(fetched),"coverageGaps":gaps,"failedAdditionalQueries":failed,"limitations":["OSM live query snapshot may differ from frozen catalogue. Unnamed peaks are not part of this rule.","The geographic proof is relative to the frozen commune polygons with conservative inward margin. Missing comparator elevation blocks dominance."]}
    write(a.out/"border-comparators.json",external);write(a.out/"border-impact.json",impact);write(a.out/"report.json",report)
    print("CIMES_FRONTIER_COVERAGE",json.dumps({k:v for k,v in report.items() if k!="borderBoxes"},ensure_ascii=False),flush=True)
    assert report["coverageCertified"],"Uncovered comparison neighborhoods; no release qualification"
if __name__=="__main__":main()
