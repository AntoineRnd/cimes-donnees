"""Conservative identity recheck + national summit dominance sensitivity.
No publication; no inheritance of the previous broad P279 exclusions.
Dominance is relative to the named catalogue, not true topographic isolation.
"""
import argparse,collections,hashlib,json,math,pathlib,time
import numpy as np
from scipy.spatial import cKDTree
from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,qualified_summit,REVIEW_TYPES,FIXED
from rarete_atlas_staging import load,digest,write
from rarete_territoriale_simulation import L,distance,summit
from rarete_nature_direct_audit import family,sparql,val,qid
# Exact direct types, never transitive ancestry. More specific direct types
# go to review, not automatic demotion.
DIRECT={"Q5":"personne","Q484170":"commune","Q486972":"localite","Q355304":"cours-eau","Q4022":"cours-eau","Q16521":"espece","Q1190554":"evenement","Q178561":"bataille","Q3839081":"catastrophe"}
def incompatible(p,t):
    cat=p.get("c")
    if t in ("commune","localite"):return cat not in ("commune","localite","ville","village","quartier")
    if t=="cours-eau":return cat not in ("riviere","fleuve","cours_eau","cours-deau","ruisseau")
    return True
def lookup(ids):
    result={};failed=[]
    for i in range(0,len(ids),70):
        batch=ids[i:i+70]
        query="SELECT DISTINCT ?item ?type ?coord WHERE { VALUES ?item { "+" ".join("wd:"+q for q in batch)+" } OPTIONAL { ?item wdt:P31 ?type } OPTIONAL { ?item wdt:P625 ?coord } }"
        try:
            rows=sparql(query)
            seen=set()
            for row in rows:
                q=val(row,"item");seen.add(q);r=result.setdefault(q,{"types":[],"coords":[]})
                if "type" in row:
                    t=val(row,"type")
                    if t not in r["types"]:r["types"].append(t)
                if "coord" in row:
                    v=row["coord"]["value"]
                    if v not in r["coords"]:r["coords"].append(v)
            if seen!=set(batch):raise ValueError("Incomplete identity response")
        except Exception as e:
            failed.extend(batch);print("CIMES_IDENTITY_BATCH_FAILED",str(e)[:160],flush=True)
        time.sleep(.5)
    return result,failed
def coordinate_distance(p,coords):
    import re
    ds=[]
    for v in coords:
        m=re.fullmatch(r"Point\(([-+0-9.eE]+) ([-+0-9.eE]+)\)",v)
        if m:
            x,y=map(float,m.groups())
            if -90<=y<=90 and -180<=x<=180:ds.append(distance(p,(y,x)))
    return min(ds) if ds else None
def classify_identity(p,e):
    if not e or not e["types"]:return "unknown",[]
    bad=[t for t in e["types"] if t in DIRECT and incompatible(p,DIRECT[t])]
    # Mixed direct types warrant review; a nearby coordinate cannot make
    # a confirmed person/commune/river/species into the physical landmark.
    if bad and len(bad)==len(e["types"]):return "reject",bad
    if bad:return "mixed-review",bad
    d=coordinate_distance(p,e["coords"])
    return ("retain-near" if d is not None and d<=1 else "retain-review"),bad
def elevation(p,m):
    if m.get("status")!="ok":return None,None
    try:z=float(p.get("ele"))
    except (TypeError,ValueError):z=None
    if z is not None and math.isfinite(z) and -100<=z<=5000 and abs(z-m["center"])<=300:return z,"catalogue"
    return m["center"],"DEM"
def xyz(p):
    y,x=map(math.radians,(p["lat"],p["lon"]))
    return [math.cos(y)*math.cos(x),math.cos(y)*math.sin(x),math.sin(y)]
def tests():
    assert classify_identity({"c":"cascade","lat":45,"lon":5},{"types":["Q484170"],"coords":["Point(5 45)"]})[0]=="reject"
    assert classify_identity({"c":"eglise","lat":45,"lon":5},{"types":["Q160742"],"coords":["Point(5 45)"]})[0]=="retain-near"
    assert classify_identity({"c":"eglise","lat":45,"lon":5},{"types":["Q5","Q160742"],"coords":["Point(5 45)"]})[0]=="mixed-review"
    assert classify_identity({"c":"eglise","lat":45,"lon":5},None)[0]=="unknown"
def main():
    tests()
    a=argparse.ArgumentParser()
    for arg in ("candidate","nature","relief","out"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));a=a.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    source,_,_,conflicts=load(a.source);assert not conflicts
    base=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text());assert digest(base)==BASE
    before=json.loads((a.candidate/"rarity-candidate-reviewed-not-live.json").read_text())
    assert len(before)==181741 and set(before)==set(base) and digest(before)=="0988367b065072ee8f50bab177e0279226aa259c883888160708020d4e858713"
    previous=json.loads((a.nature/"type-mismatches.json").read_text())
    old_review=json.loads((a.relief/"wikidata-review-20.json").read_text())
    measured=json.loads((a.relief/"relief-cache.json").read_text())
    peaks=sorted(k for k in before if summit(source[k]));assert set(peaks)==set(measured)
    evidence,failed=lookup(sorted({r["qid"] for r in previous if qid(r["qid"])}))
    write(a.out/"identity-evidence.json",{"items":evidence,"failed":failed})
    scored,type_base,bonus,_=historical_scores(source,base)
    clean=dict(before);reject=set();review=[]
    for r in previous:
        k=r["id"];p=dict(source[k]);e=evidence.get(r["qid"]);state,bad=classify_identity(p,e)
        if state=="reject":
            reject.add(k)
            if k in REVIEW_TYPES:p["c"],p["t2"]=REVIEW_TYPES[k]
            p.update(sl=0,wd=None,wp=None,wikipedia=None)
            sc=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base),3)
            cap=max(int(qualified_summit(p)),2 if sc>=4.25 and not scored[k]["gen"] else 1 if sc>=2 else 0)
            clean[k]=L[min(L.index(before[k]),cap)]
        review.append({**r,"decision":state,"directTypes":e["types"] if e else [],"distanceKm":coordinate_distance(p,e["coords"]) if e else None,"newAfter":clean[k]})
    assert all(L.index(clean[k])<=L.index(before[k]) for k in before)
    byid={r["id"]:r for r in review};old20=[byid[r["id"]] for r in old_review]
    changed=[r for r in review if r["newAfter"]!=r["before"]]
    new20=sorted((r for r in changed if r["before"]=="remarquable"),key=lambda r:hashlib.sha256(("CIMES-direct-type-review-v2"+r["id"]).encode()).hexdigest())[:20]
    exceptional7=sorted((r for r in changed if r["before"]=="exceptionnelle"),key=lambda r:r["id"])
    write(a.out/"exceptional-review-all.json",exceptional7)
    for r in exceptional7:print("CIMES_IDENTITY_EXCEPTIONAL_REVIEW",json.dumps(r,ensure_ascii=False),flush=True)
    write(a.out/"identity-recheck.json",review);write(a.out/"old-review-20-rechecked.json",old20);write(a.out/"new-review-20.json",new20)
    identity={"scope":len(previous),"failedQIDs":len(failed),"decisions":dict(collections.Counter(r["decision"] for r in review)),"oldChanges":sum(r["before"]!=r["after"] for r in previous),"newChanges":len(changed),"transitions":dict(collections.Counter(r["before"]+"->"+r["newAfter"] for r in changed))}
    print("CIMES_IDENTITY_V2",json.dumps(identity,ensure_ascii=False),flush=True)
    for r in old20:print("CIMES_IDENTITY_OLD20",json.dumps(r,ensure_ascii=False),flush=True)
    for r in new20:print("CIMES_IDENTITY_NEW20",json.dumps(r,ensure_ascii=False),flush=True)
    # Use original relief cache (not already corrected). Compare all named peaks,
    # including those with no bonus. Missing elevation prevents declaring dominance.
    zs=[];origins=collections.Counter()
    for k in peaks:
        z,origin=elevation(source[k],measured[k]);zs.append(z);origins[origin or "unknown"]+=1
    tree=cKDTree(np.array([xyz(source[k]) for k in peaks]))
    radii={r:2*math.sin(r/6371/2) for r in (3,6,10)}
    maps={v:dict(clean) for v in ("iso_2km","iso_3km","iso_2km_250m","iso_3km_250m","iso10_2km","iso10_2km_250m")}
    # Sensitivity to a strict relief gate vs lower relief gate. Protection bonus
    # deliberately withheld until national coverage is approved.
    variants={"iso_2km":(2,500),"iso_3km":(3,500),"iso_2km_250m":(2,250),"iso_3km_250m":(3,250),"iso10_2km":(2,500),"iso10_2km_250m":(2,250)}
    rows={};promos=[]
    for i,k in enumerate(peaks):
        p=dict(source[k]);m=measured[k];z=zs[i]
        if z is None:rows[k]={"status":"unknown"};continue
        wins={};near={}
        for r,chord in radii.items():
            js=[j for j in tree.query_ball_point(tree.data[i],chord) if j!=i]
            higher=[j for j in js if zs[j] is not None and zs[j]>z]
            unknown=sum(zs[j] is None for j in js)
            wins[r]=not higher and not unknown
            near[r]={"higher":len(higher),"unknown":unknown}
        # A tie is not a higher summit. Duplicate identities can inflate rarity;
        # report equal-height neighbors for later deduplication.
        ties=sum(j!=i and zs[j]==z for j in tree.query_ball_point(tree.data[i],radii[3]))
        relief={r:round(max(0,z-m["center"]+m[f"relief{r}km"]),1) if m[f"relief{r}km"]>0 else 0 for r in (2,3)}
        iso=1.0 if wins[6] else .5 if wins[3] else 0
        iso10=1.5 if wins[10] else iso
        row={"status":"ok","elevation":z,"relief":relief,"dominanceBonus":iso,"dominance10Bonus":iso10,"neighbors":near,"ties3km":ties,"variants":{}}
        if k in REVIEW_TYPES:p["c"],p["t2"]=REVIEW_TYPES[k]
        if k in reject:p.update(sl=0,wd=None,wp=None,wikipedia=None)
        raw=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base),3)
        mh=1.5 if p.get("mh")==2 else .75 if p.get("mh")==1 else .5 if p.get("mho") else 0
        for label,(radius,threshold) in variants.items():
            rb=(iso10 if label.startswith("iso10_") else iso) if relief[radius]>=threshold else 0
            inc=max(0,min(1.5,mh+rb)-mh)
            sc=round(raw+inc,3);level=2 if sc>=4.25 and not scored[k]["gen"] else 1 if sc>=2 else 0
            maps[label][k]=L[max(L.index(clean[k]),level)] if rb else clean[k]
            row["variants"][label]={"bonus":rb,"score":sc,"rarity":maps[label][k]}
            if maps[label][k]!=clean[k]:promos.append({"id":k,"name":p["n"],"variant":label,"before":clean[k],"after":maps[label][k],"relief":relief[radius],"bonus":rb})
        rows[k]=row
    def summarize(ids,m):
        ids=list(ids);n=len(ids)
        return {"total":n,"counts":[sum(m[k]==v for k in ids) for v in L],"pct":[round(sum(m[k]==v for k in ids)*100/n,3) if n else 0 for v in L]}
    centers={"Grenoble":FIXED["Grenoble"][0],"Biviers":(45.236,5.804),"Saint-Véran":(44.702,6.868)}
    areas={}
    for city,xy in centers.items():
        local=[k for k in before if abs(source[k]["lat"]-xy[0])<.13 and abs(source[k]["lon"]-xy[1])<.22 and distance(source[k],xy)<=12]
        peakset=[k for k in local if k in rows and rows[k]["status"]=="ok"]
        areas[city]={"peaksMeasured":len(peakset),"baseline":summarize(local,clean),"variants":{}}
        for label in variants:
            areas[city]["variants"][label]={"exceptionalSummits":sum(maps[label][k]=="exceptionnelle" for k in peakset),"exceptionalSummitNames":[source[k]["n"] for k in peakset if maps[label][k]=="exceptionnelle"],"rarity":summarize(local,maps[label]),"positiveBonus":sum(rows[k]["variants"][label]["bonus"]>0 for k in peakset),"fullBonus":sum(rows[k]["variants"][label]["bonus"]==1 for k in peakset),"newExceptionals":[r for r in promos if r["variant"]==label and r["id"] in local and r["after"]=="exceptionnelle"]}
    witnesses=[{"id":k,"name":source[k]["n"],"before":clean[k],**rows[k]} for k in peaks if source[k]["n"].casefold() in ("chamechaude","moucherotte","le moucherotte","dent de crolles","charmant som","puy de dôme","puy de sancy","grand ballon","crêt de la neige","mont ventoux","pic du midi de bigorre","pic du midi")]
    # Search all catalogue entries, including miscategorized landmarks and aliases.
    from rarete_nature_direct_audit import norm
    targetnames={"cret de la neige","puy de dome","puy de sancy","le puy de dome","le puy de sancy","sancy","grand ballon","mont ventoux"}
    targets=[]
    for k,p in source.items():
        name=norm(p.get("n") or "")
        if name in targetnames or "puy de dome" in name or "puy de sancy" in name:
            targets.append({"id":k,"name":p.get("n"),"category":p.get("c"),"qid":p.get("wd"),"p31":p.get("p31"),"sitelinks":p.get("sl"),"ele":p.get("ele"),"lat":p.get("lat"),"lon":p.get("lon"),"baseline":before.get(k),"clean":clean.get(k),"dominance":rows.get(k),"score":scored.get(k)})
    write(a.out/"target-identity-review.json",targets)
    for row in targets:print("CIMES_TARGET_IDENTITY",json.dumps(row,ensure_ascii=False),flush=True)
    groups={f:[k for k in before if family(source[k])==f] for f in ("nature","sommets-cols","patrimoine","autres")}
    report={"status":"sensitivity-not-live","identity":identity,"elevationSources":dict(origins),"national":{v:summarize(before,m) for v,m in maps.items()},"families":{v:{f:summarize(ids,m) for f,ids in groups.items()} for v,m in maps.items()},"areas":areas,"witnesses":witnesses,"limitations":["Direct exact type recheck on previous flagged set, not full catalogue; specific subtypes and mixed or distant entities need review.","No protection bonus until national coverage is verified.","Catalogue-relative dominance, not true isolation; border and unnamed peaks can affect results.","Elevation provenance not independently certified; missing neighboring elevation blocks dominance.","No production change."]}
    write(a.out/"report.json",report);write(a.out/"dominance-cache.json",rows);write(a.out/"promotions.json",promos)
    print("CIMES_ISOLATION_NATIONAL",json.dumps({k:report[k] for k in ("national","families","elevationSources")},ensure_ascii=False),flush=True)
    for city,v in areas.items():print("CIMES_ISOLATION_LOCAL",json.dumps({"city":city,**v},ensure_ascii=False),flush=True)
    print("CIMES_ISOLATION_WITNESSES",json.dumps(witnesses,ensure_ascii=False),flush=True)
    if failed:raise SystemExit("Identity evidence incomplete; staged results only")
if __name__=="__main__":main()
