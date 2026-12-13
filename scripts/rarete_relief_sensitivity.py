"""Follow-up nature audit: direct-evidence funnel, P31 transitions, local relief.
No production publication, no terrain-based access or difficulty claims.
Copernicus GLO-90 is a surface model, not exact topographic prominence.
"""
import argparse,collections,hashlib,json,math,pathlib,time,urllib.request
import numpy as np
import rasterio
from rasterio.windows import from_bounds
from functools import lru_cache
from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,REVIEW_TYPES,FIXED
from rarete_atlas_staging import load,digest,write,global_geometry,global_matches
from rarete_territoriale_simulation import L,distance,summit
from rarete_nature_direct_audit import family,protection_increment
from shapely.geometry import Point
import re,unicodedata
BUCKET="https://copernicus-dem-90m.s3.amazonaws.com/"
def tile_name(y,x):
    return f"Copernicus_DSM_COG_30_{'N' if y>=0 else 'S'}{abs(y):02d}_00_{'E' if x>=0 else 'W'}{abs(x):03d}_00_DEM"
def get(url,path):
    if path.exists():return
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"CIMES-public-geodata-audit/1.0"}),timeout=90) as r,path.with_suffix(".part").open("wb") as f:
                import shutil;shutil.copyfileobj(r,f)
            path.with_suffix(".part").replace(path);return
        except Exception:
            if attempt==2:raise
            time.sleep(2**attempt)
class Terrain:
    def __init__(self,root):
        self.root=root;root.mkdir(parents=True,exist_ok=True)
        get(BUCKET+"tileList.txt",root/"tileList.txt")
        self.tiles=set((root/"tileList.txt").read_text().split())
        self.failed={};self.hashes={}
    @lru_cache(maxsize=24)
    def tile(self,y,x):
        name=tile_name(y,x)
        if name not in self.tiles:
            self.failed[name]="not-listed";return None
        path=self.root/(name+".tif")
        try:
            get(BUCKET+name+"/"+name+".tif",path)
            with rasterio.open(path) as ds:
                assert ds.crs.to_epsg()==4326
                z=ds.read(1,masked=True).astype("float32").filled(np.nan)
                transform=ds.transform
                assert transform.b==transform.d==0 and transform.a>0 and transform.e<0
            self.hashes[name]=hashlib.sha256(path.read_bytes()).hexdigest()
            return z,transform
        except Exception as e:
            self.failed[name]=str(e)[:180];return None
    def measure(self,p):
        lat,lon=p["lat"],p["lon"];dy=3000/110540;dx=3000/(111320*math.cos(math.radians(lat)))
        minimum={2000:[],3000:[]};counts={2000:0,3000:0};center=None;missing=[]
        for y in range(math.floor(lat-dy),math.floor(lat+dy)+1):
            for x in range(math.floor(lon-dx),math.floor(lon+dx)+1):
                tile=self.tile(y,x)
                if tile is None:
                    missing.append(tile_name(y,x));continue
                z,t=tile;h,w=z.shape
                win=from_bounds(lon-dx,lat-dy,lon+dx,lat+dy,transform=t)
                r0=max(0,math.floor(win.row_off));r1=min(h,math.ceil(win.row_off+win.height))
                c0=max(0,math.floor(win.col_off));c1=min(w,math.ceil(win.col_off+win.width))
                if r1<=r0 or c1<=c0:continue
                yy=t.f+(np.arange(r0,r1)+.5)*t.e
                xx=t.c+(np.arange(c0,c1)+.5)*t.a
                d2=((yy[:,None]-lat)*110540)**2+((xx[None,:]-lon)*111320*math.cos(math.radians(lat)))**2
                values=z[r0:r1,c0:c1]
                for r in minimum:
                    v=values[(d2<=r*r)&np.isfinite(values)]
                    if v.size:minimum[r].append(float(v.min()));counts[r]+=int(v.size)
                if math.floor(lat)==y and math.floor(lon)==x:
                    col,row=(~t)*(lon,lat);row,col=int(math.floor(row)),int(math.floor(col))
                    if 0<=row<h and 0<=col<w and np.isfinite(z[row,col]):center=float(z[row,col])
        # Do not silently substitute zero for missing DEM coverage.
        if center is None or missing or not minimum[2000] or not minimum[3000]:
            return {"status":"missing","missingTiles":missing,"center":center}
        return {"status":"ok","center":round(center,1),"relief2km":round(max(0,center-min(minimum[2000])),1),"relief3km":round(max(0,center-min(minimum[3000])),1),"sampleCounts":counts}
def bonus_relief(value,a,b):return 1.0 if value>=b else .5 if value>=a else 0
def tests():
    assert bonus_relief(299,300,600)==0 and bonus_relief(300,300,600)==.5 and bonus_relief(600,300,600)==1
    assert min(1.5,1.5+1)==1.5
    assert tile_name(45,5)=="Copernicus_DSM_COG_30_N45_00_E005_00_DEM"
def main():
    tests()
    a=argparse.ArgumentParser();a.add_argument("--nature",type=pathlib.Path,required=True);a.add_argument("--candidate",type=pathlib.Path,required=True);a.add_argument("--out",type=pathlib.Path,required=True);a.add_argument("--tiles",type=pathlib.Path,required=True);a.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));a.add_argument("--cached-relief",type=pathlib.Path);a.add_argument("--massif-xlsx",type=pathlib.Path);a=a.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    source,_,_,conflicts=load(a.source);assert not conflicts
    base=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text());assert digest(base)==BASE
    before=json.loads((a.candidate/"rarity-candidate-reviewed-not-live.json").read_text())
    direct=json.loads((a.nature/"candidate-direct-evidence-not-live.json").read_text())
    mismatch=json.loads((a.nature/"type-mismatches.json").read_text())
    prot=json.loads((a.nature/"direct-protection-rows.json").read_text())
    held=json.loads((a.nature/"held-identity.json").read_text())
    assert len(before)==181741 and set(before)==set(base)==set(direct)
    assert digest(before)=="0988367b065072ee8f50bab177e0279226aa259c883888160708020d4e858713"
    transitions=collections.Counter(r["before"]+"->"+r["after"] for r in mismatch if r["before"]!=r["after"])
    up=sum(L.index(r["after"])>L.index(r["before"]) for r in mismatch);down=sum(L.index(r["after"])<L.index(r["before"]) for r in mismatch)
    assert up==0 and down==457
    # Fixed, stratified 20 examples; include the four named cases if present.
    changed=[r for r in mismatch if r["before"]!=r["after"]]
    selected=[];selected_ids=set()
    for r in mismatch:
        if any(s in r["name"].casefold() for s in ("steige","agen-d'aveyron","taufkirchen","source du gardon")):
            selected.append(r);selected_ids.add(r["id"])
    selected=selected[:20];selected_ids={r["id"] for r in selected}
    for transition in sorted(transitions):
        pool=sorted((r for r in changed if r["before"]+"->"+r["after"]==transition),key=lambda r:hashlib.sha256(("CIMES-review-v1"+r["id"]).encode()).hexdigest())
        for r in pool[:5]:
            if r["id"] not in selected_ids and len(selected)<20:selected.append(r);selected_ids.add(r["id"])
    for r in sorted(changed,key=lambda r:hashlib.sha256(("CIMES-review-v1"+r["id"]).encode()).hexdigest()):
        if len(selected)>=20:break
        if r["id"] not in selected_ids:selected.append(r);selected_ids.add(r["id"])
    scored,type_base,bonus,_=historical_scores(source,base)
    mismatch_ids={r["id"] for r in mismatch};protection={r["id"]:r for r in prot}
    direct_funnel={"directDesignationAssociations":len(prot)+len(held),"identityAccepted":len(prot),"identityHeld":len(held),"scoreIncreased":sum(r["increment"]>0 for r in prot),"rarityIncreased":sum(r["after"]!=r["afterType"] for r in prot)}
    review=[{**r,"category":source[r["id"]].get("c"),"description":source[r["id"]].get("desc"),"sitelinks":source[r["id"]].get("sl",0),"wikidataUrl":"https://www.wikidata.org/wiki/"+r["qid"],"manualStatus":"pending"} for r in selected]
    write(a.out/"wikidata-review-20.json",review)
    print("CIMES_WIKIDATA_TRANSITIONS",json.dumps({"up":up,"down":down,"transitions":dict(transitions)},ensure_ascii=False),flush=True)
    print("CIMES_DIRECT_PROTECTION_FUNNEL",json.dumps(direct_funnel),flush=True)
    for r in review:print("CIMES_WIKIDATA_REVIEW",json.dumps(r,ensure_ascii=False),flush=True)
    terrain=None if a.cached_relief else Terrain(a.tiles)
    peaks=[k for k in sorted(before) if summit(source[k])]
    assert len(peaks)==22782
    # Spatial sort minimizes raster reloading. Cache results as a reusable artifact.
    peaks.sort(key=lambda k:(math.floor(source[k]["lat"]),math.floor(source[k]["lon"]),source[k]["lat"],source[k]["lon"]))
    if a.cached_relief:
        measured=json.loads(a.cached_relief.read_text())
        assert set(measured)==set(peaks)
        provenance={"model":"Copernicus DEM GLO-90 COG","reusedCacheSha256":hashlib.sha256(a.cached_relief.read_bytes()).hexdigest()}
    else:
        measured={}
        for i,k in enumerate(peaks):
            measured[k]=terrain.measure(source[k])
            if (i+1)%1000==0:
                write(a.out/"relief-cache.json",measured)
                print("CIMES_RELIEF_PROGRESS",i+1,"/",len(peaks),flush=True)
        provenance={"model":"Copernicus DEM GLO-90 COG","source":BUCKET,"tilesSha256":terrain.hashes,"missingTiles":terrain.failed}
    # Cached old relief is center-minus-minimum, rounded to 0.1m. Preserve
    # zero as an ambiguous lower bound when the center was below all samples.
    elevation_sources=collections.Counter();discrepancies=[]
    for k in peaks:
        m=measured[k]
        if m["status"]!="ok":continue
        raw=source[k].get("ele")
        try:ele=float(raw) if raw is not None else None
        except (TypeError,ValueError):ele=None
        if ele is not None and math.isfinite(ele) and -100<=ele<=5000 and abs(ele-m["center"])<=300:
            for r in (2,3):
                old=m[f"relief{r}km"]
                m[f"relief{r}km"]=round(max(0,ele-m["center"]+old),1) if old>0 else 0
            elevation_sources["catalogue-ele"]+=1
        else:
            elevation_sources["DEM-center"]+=1
            if ele is not None:discrepancies.append({"id":k,"name":source[k]["n"],"ele":ele,"dem":m["center"]})
    write(a.out/"relief-cache.json",measured)
    write(a.out/"terrain-provenance.json",provenance)
    write(a.out/"elevation-review.json",{"sources":dict(elevation_sources),"discrepancies":discrepancies})
    print("CIMES_ELEVATION_SOURCES",json.dumps(dict(elevation_sources)),flush=True)
    variants={"r2_300_600":(2000,300,600),"r3_300_600":(3000,300,600),"r2_500_1000":(2000,500,1000),"r3_500_1000":(3000,500,1000),"r2_800_1400":(2000,800,1400),"r2_1000_1500":(2000,1000,1500)}
    maps={label:dict(direct) for label in variants};rows=[]
    for k in peaks:
        m=measured[k];p=dict(source[k])
        if m["status"]!="ok":continue
        if k in REVIEW_TYPES:p["c"],p["t2"]=REVIEW_TYPES[k]
        if k in mismatch_ids:p.update(sl=0,wd=None,wp=None,wikipedia=None)
        raw=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base),3)
        protected=protection.get(k,{}).get("increment",0)
        mh=1.5 if p.get("mh")==2 else .75 if p.get("mh")==1 else .5 if p.get("mho") else 0
        for label,(radius,lo,hi) in variants.items():
            value=m[f"relief{radius//1000}km"];rb=bonus_relief(value,lo,hi)
            # Cap all protection/relief evidence, including already counted MH.
            increment=max(0,min(1.5,mh+protected+rb)-mh)
            sc=round(raw+increment,3)
            level=2 if sc>=4.25 and not scored[k]["gen"] else 1 if sc>=2 else 0
            maps[label][k]=L[max(L.index(direct[k]),level)] if rb else direct[k]
            if maps[label][k]!=direct[k]:rows.append({"id":k,"name":p["n"],"variant":label,"family":family(p),"relief":value,"reliefBonus":rb,"protectionIncrement":protected,"totalIncrement":increment,"score":sc,"before":direct[k],"after":maps[label][k]})
    def summary(ids,m):
        ids=list(ids);n=len(ids)
        return {"total":n,"counts":[sum(m[k]==v for k in ids) for v in L],"pct":[round(sum(m[k]==v for k in ids)*100/n,3) if n else 0 for v in L]}
    centers={"Grenoble":FIXED["Grenoble"][0],"Biviers":(45.236,5.804),"Saint-Véran":(44.702,6.868)}
    areas={}
    for city,xy in centers.items():
        local=[k for k in before if abs(source[k]["lat"]-xy[0])<.13 and abs(source[k]["lon"]-xy[1])<.22 and distance(source[k],xy)<=12]
        local_peaks=[k for k in local if k in measured and measured[k]["status"]=="ok"]
        areas[city]={"baseline":summary(local,direct),"variants":{}}
        for label,(radius,lo,hi) in variants.items():
            above=sum(measured[k][f"relief{radius//1000}km"]>=lo for k in local_peaks)
            promotions=[r for r in rows if r["variant"]==label and r["id"] in local and r["after"]=="exceptionnelle"]
            areas[city]["variants"][label]={"counts":summary(local,maps[label]),"peaksMeasured":len(local_peaks),"peaksAboveLowerThreshold":above,"newExceptionals":promotions}
    groups={f:[k for k in before if family(source[k])==f] for f in ("nature","sommets-cols","patrimoine","autres")}
    massifs={}
    if a.massif_xlsx:
        import pandas as pd
        sheets=pd.read_excel(a.massif_xlsx,sheet_name=None,header=None,dtype=str)
        from rarete_nature_direct_audit import norm
        names={"alpes":"Alpes","massif central":"Massif central","pyrenees":"Pyrénées","jura":"Jura","vosges":"Vosges","massif jurassien":"Jura","massif vosgien":"Vosges","corse":"Corse"}
        mapping={}
        for sheet,frame in sheets.items():
            for row in frame.itertuples(index=False,name=None):
                values=[str(v).strip() for v in row if pd.notna(v)]
                codes=[v.zfill(5) for v in values if re.fullmatch(r"(?:[0-9]{4,5}|2[AB][0-9]{3})",v)]
                labels={names[norm(v)] for v in values if norm(v) in names}
                if len(codes)==1 and len(labels)==1:
                    code=codes[0];label=next(iter(labels))
                    if code in mapping and mapping[code]!=label:raise ValueError("Massif code conflict")
                    mapping[code]=label
        print("CIMES_MASSIF_MAPPING",json.dumps({"rows":len(mapping),"groups":dict(collections.Counter(mapping.values()))}),flush=True)
        assert len(mapping)>3000 and set(mapping.values())>={"Alpes","Pyrénées","Massif central","Vosges","Jura"}
        tree,shapes,codes=global_geometry(a.source)
        groups_massif=collections.defaultdict(list)
        for k in peaks:
            p=source[k];hits=global_matches(Point(p["lon"],p["lat"]),tree,codes)
            name=mapping.get(hits[0],"Hors périmètre / non rattaché") if len(hits)==1 else "Non résolu"
            groups_massif[name].append(k)
        for name,ids in groups_massif.items():
            massifs[name]={}
            for label,(radius,lo,hi) in variants.items():
                known=[k for k in ids if measured[k]["status"]=="ok"]
                massifs[name][label]={"rarity":summary(ids,maps[label]),"measured":len(known),"bonusPositive":sum(measured[k][f"relief{radius//1000}km"]>=lo for k in known),"bonusFull":sum(measured[k][f"relief{radius//1000}km"]>=hi for k in known)}
        print("CIMES_RELIEF_MASSIFS",json.dumps(massifs,ensure_ascii=False),flush=True)
    report={"massifs":massifs,"elevationSources":dict(elevation_sources),"status":"sensitivity-not-live","directFunnel":direct_funnel,"wikidataTransitions":{"up":up,"down":down,"transitions":dict(transitions)},"measured":sum(v["status"]=="ok" for v in measured.values()),"summits":len(peaks),"national":{label:summary(before,m) for label,m in maps.items()},"families":{label:{f:summary(ids,m) for f,ids in groups.items()} for label,m in maps.items()},"areas":areas,"limitations":["GLO-90 surface relief, not prominence or route ascent; no access guarantee.","Direct protection only; official geometry results must be merged before combined final scoring.","Missing DEM is unknown, not zero; no bonus from unknown values.","Saint-Véran and Biviers centers approximate; geodesic 12 km.","No publication."]}
    write(a.out/"report.json",report);write(a.out/"relief-promotions.json",rows)
    print("CIMES_RELIEF_NATIONAL",json.dumps({k:report[k] for k in ("measured","summits","national","families")},ensure_ascii=False),flush=True)
    for city,v in areas.items():print("CIMES_RELIEF_LOCAL",json.dumps({"city":city,**v},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
