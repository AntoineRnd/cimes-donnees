"""V1 summit duplicate inventory. Read-only; no IDs removed or cards merged.
Only exact normalized summit names, strict <500 m, strict <20 m altitude.
"""
import argparse,collections,json,pathlib,math
from rarete_atlas_staging import load,write
from rarete_territoriale_simulation import summit,distance
from rarete_nature_direct_audit import norm
def pair(p,q):
    try:z=float(p.get("ele"));w=float(q.get("ele"))
    except (TypeError,ValueError):return None
    if not math.isfinite(z) or not math.isfinite(w) or abs(z-w)>=20:return None
    if not norm(p["n"]) or norm(p["n"])!=norm(q["n"]):return None
    d=distance(p,(q["lat"],q["lon"]))*1000
    return (round(d,2),abs(z-w)) if d<500 else None
def main():
    a=argparse.ArgumentParser()
    a.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"))
    a.add_argument("--isolation",type=pathlib.Path,required=True)
    a.add_argument("--out",type=pathlib.Path,required=True)
    a=a.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    source,_,_,conflicts=load(a.source);assert not conflicts
    rows=json.loads((a.isolation/"dominance-cache.json").read_text())
    assert len(rows)==22782 and set(rows)<=set(source)
    byname=collections.defaultdict(list)
    for k in sorted(rows):
        p=source[k];assert summit(p)
        byname[norm(p["n"])].append(k)
    pairs=[];adj=collections.defaultdict(set)
    for ids in byname.values():
        for i,k in enumerate(ids):
            for j in ids[i+1:]:
                v=pair(source[k],source[j])
                if v is None:continue
                pairs.append({"a":k,"b":j,"name":source[k]["n"],"distanceM":v[0],"altitudeDifferenceM":v[1]})
                adj[k].add(j);adj[j].add(k)
    def info(k):
        p=source[k];row=rows.get(k,{})
        return {"id":k,"name":p["n"],"category":p.get("c"),"lat":p["lat"],"lon":p["lon"],"ele":p.get("ele"),"qid":p.get("wd"),"sl":p.get("sl"),"dominance":row.get("dominance10Bonus"),"variant":row.get("variants",{}).get("iso10_2km_250m")}
    groups=[];seen=set()
    for k in sorted(adj):
        if k in seen:continue
        stack=[k];ids=set()
        while stack:
            x=stack.pop()
            if x in ids:continue
            ids.add(x);stack.extend(adj[x]-ids)
        seen|=ids
        clique=all(j in adj[i] for i in ids for j in ids if i!=j)
        qids={source[x].get("wd") for x in ids if source[x].get("wd")}
        groups.append({"name":source[k]["n"],"entries":[info(x) for x in sorted(ids)],"allPairsMeetRule":clique,"conflictingQids":len(qids)>1,"requiresReview":not clique or len(qids)>1})
    targets={}
    for name,xy in {"Puy de Dôme":(45.772,2.965),"Puy de Sancy":(45.52822,2.814)}.items():
        near=[]
        for k,p in source.items():
            if abs(p["lat"]-xy[0])>.012 or abs(p["lon"]-xy[1])>.018:continue
            d=distance(p,xy)*1000
            if d<=1000:near.append({**info(k),"distanceM":round(d,1)})
        targets[name]={"approximateCenter":xy,"radiusM":1000,"entries":sorted(near,key=lambda r:r["distanceM"])}
    report={"status":"inventory-only-not-live","summits":len(rows),"pairs":len(pairs),"groups":len(groups),"entriesAffected":len(seen),"groupsMeetingAllPairRule":sum(g["allPairsMeetRule"] and not g["conflictingQids"] for g in groups),"groupsNeedingReview":sum(g["requiresReview"] for g in groups),"groupsWithCret":[g for g in groups if norm(g["name"])=="cret de la neige"],"coordinateSearch":targets}
    write(a.out/"report.json",report);write(a.out/"duplicate-pairs.json",pairs);write(a.out/"duplicate-groups.json",groups)
    print("CIMES_DUPLICATE_INVENTORY",json.dumps({k:v for k,v in report.items() if k!="coordinateSearch"},ensure_ascii=False),flush=True)
    for k,v in targets.items():print("CIMES_PUY_COORDINATE",json.dumps({"name":k,**v},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
