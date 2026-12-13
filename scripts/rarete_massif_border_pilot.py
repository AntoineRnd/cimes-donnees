"""Independent massif / cross-border audit of the frozen isolation simulation.
Comparison-only OSM peaks are never exported as cards. Broad border boxes are
a pilot coverage approximation, not certification of the international boundary.
"""
import argparse,collections,hashlib,json,math,pathlib,re,time,urllib.request,urllib.parse
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from shapely.geometry import Point
from rarete_atlas_staging import load,write,global_geometry,global_matches
from rarete_nature_direct_audit import norm
from rarete_identity_isolation_sensitivity import xyz
from rarete_territoriale_simulation import L
BOXES={"pyrenees":(42,-2.1,43.6,3.4),"alpes-sud":(43.5,6.1,45.1,8.0),"alpes-nord":(44.9,6.0,46.6,8.2),"jura-suisse":(45.8,5.6,48.0,8.1),"rhin":(47.3,7.0,49.2,8.6),"nord-est":(48.7,3.8,50.4,8.0),"nord":(49.7,2.1,51.3,4.7)}
NAMES={"alpes":"Alpes","massif des alpes":"Alpes","massif alpin":"Alpes","massif central":"Massif central","pyrenees":"Pyrénées","massif des pyrenees":"Pyrénées","jura":"Jura","massif du jura":"Jura","massif jurassien":"Jura","vosges":"Vosges","massif des vosges":"Vosges","massif vosgien":"Vosges","corse":"Corse"}
def parse_massifs(path):
    # The official COG 2022 workbook has explanatory sheets and an actual
    # inventory named Perimetre. Do not mix in historical merged communes.
    frame=pd.read_excel(path,sheet_name="Perimetre",header=2,dtype=str)
    assert {"ANNEE_COG","MASSIF","INSEE_COM"}<=set(frame.columns),list(frame.columns)
    mapping=collections.defaultdict(set)
    unknown=collections.Counter()
    for _,row in frame.iterrows():
        if pd.isna(row["INSEE_COM"]):continue
        code=str(row["INSEE_COM"]).strip().zfill(5)
        name=NAMES.get(norm(str(row["MASSIF"])))
        if not re.fullmatch(r"(?:[0-9]{5}|2[AB][0-9]{3})",code):continue
        if name:mapping[code].add(name)
        else:unknown[str(row["MASSIF"])]+=1
    # Multiple legal massif memberships are explicitly represented, not guessed.
    return {k:sorted(v) for k,v in mapping.items()},[{"sheet":"Perimetre","columns":list(frame.columns),"rows":len(frame),"otherMassifs":dict(unknown),"multiMembership":sum(len(v)>1 for v in mapping.values())}]
def fetch_box(box):
    q='[out:json][timeout:90];node["natural"="peak"]["name"]('+','.join(map(str,box))+');out body;'
    req=urllib.request.Request("https://overpass-api.de/api/interpreter",data=urllib.parse.urlencode({"data":q}).encode(),headers={"User-Agent":"CIMES-public-catalogue-audit/1.0"})
    for i in range(3):
        try:
            with urllib.request.urlopen(req,timeout=120) as f:d=json.load(f)
            if d.get("remark"):raise ValueError(d["remark"])
            assert isinstance(d.get("elements"),list)
            return d
        except Exception:
            if i==2:raise
            time.sleep(10*(i+1))
def ele(v):
    try:z=float(str(v).strip().replace(",","."))
    except (ValueError,TypeError):return None
    return z if math.isfinite(z) and -100<=z<=5000 else None
def main():
    a=argparse.ArgumentParser()
    for arg in ("source","isolation","massifs","out"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--cached-border",type=pathlib.Path);a=a.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    source,_,_,conflicts=load(a.source);assert not conflicts
    rows=json.loads((a.isolation/"dominance-cache.json").read_text())
    assert len(rows)==22782 and set(rows)<=set(source)
    keys=sorted(k for k in rows if rows[k]["status"]=="ok")
    variants=sorted(rows[keys[0]]["variants"])
    tree=cKDTree(np.array([xyz(source[k]) for k in keys]));radius={r:2*math.sin(r/6371/2) for r in (3,6,10)}
    mapping,schemas=parse_massifs(a.massifs);write(a.out/"massif-schema.json",schemas)
    print("CIMES_MASSIF_SCHEMA",json.dumps(schemas,ensure_ascii=False),flush=True)
    print("CIMES_MASSIF_CODES",json.dumps({"rows":len(mapping),"groups":dict(collections.Counter(v for names in mapping.values() for v in names))}),flush=True)
    massif_ok=len(mapping)>3000 and {v for names in mapping.values() for v in names}>={"Alpes","Pyrénées","Massif central","Vosges","Jura"}
    if massif_ok:
        gtree,shapes,codes=global_geometry(a.source)
        groups=collections.defaultdict(list)
        for k in keys:
            p=source[k];hits=global_matches(Point(p["lon"],p["lat"]),gtree,codes)
            names=mapping.get(hits[0],[]) if len(hits)==1 else []
            name=names[0] if len(names)==1 else "Appartenance multiple" if len(names)>1 else "Hors périmètre / non rattaché" if len(hits)==1 else "Non résolu"
            groups[name].append(k)
        stats={name:{v:{"summits":len(ids),"exceptional":sum(rows[k]["variants"][v]["rarity"]=="exceptionnelle" for k in ids),"bonusPositive":sum(rows[k]["variants"][v]["bonus"]>0 for k in ids),"bonusFull":sum(rows[k]["variants"][v]["bonus"]==(1.5 if v.startswith("iso10_") else 1) for k in ids)} for v in variants} for name,ids in groups.items()}
        write(a.out/"massif-report.json",stats);print("CIMES_MASSIF_REPORT",json.dumps(stats,ensure_ascii=False),flush=True)
    external={};coverage={};failures={}
    if a.cached_border:
        previous=json.loads((a.cached_border/"report.json").read_text())
        coverage=previous["borderBoxes"];failures=previous["failedBoxes"]
        external=json.loads((a.cached_border/"border-comparators.json").read_text())
        assert not failures and set(coverage)==set(BOXES)
        assert len(external)==previous["externalComparators"]
        print("CIMES_BORDER_CACHE_REUSED",len(external),flush=True)
    else:
        for name,box in BOXES.items():
            try:
                d=fetch_box(box);coverage[name]={"bbox":box,"timestamp":d.get("osm3s",{}).get("timestamp_osm_base"),"nodes":len(d["elements"])}
                for e in d["elements"]:
                    ident="n"+str(e["id"])
                    if ident in rows:continue
                    tags=e.get("tags",{});p={"id":ident,"n":tags.get("name"),"lat":e["lat"],"lon":e["lon"],"ele":ele(tags.get("ele"))}
                    external[ident]=p
            except Exception as e:failures[name]=str(e)[:200]
            time.sleep(2)
    write(a.out/"border-comparators.json",external)
    conflicts_by_peak=collections.defaultdict(lambda:{kind+str(r):[] for kind in ("higher","unknown") for r in (3,6,10)})
    for e in external.values():
        hits=tree.query_ball_point(xyz(e),radius[10])
        for i in hits:
            k=keys[i];z=rows[k]["elevation"]
            # Exact same OSM node was removed above; near duplicate needs review.
            d=float(np.linalg.norm(tree.data[i]-xyz(e)))
            if e["ele"] is None:kind="unknown"
            elif e["ele"]>z:kind="higher"
            else:continue
            item={"id":e["id"],"name":e["n"],"ele":e["ele"]}
            for r,chord in radius.items():
                if d<=chord:conflicts_by_peak[k][kind+str(r)].append(item)
    affected=[]
    for k,c in conflicts_by_peak.items():
        old=rows[k]["dominance10Bonus"]
        new=0 if c["higher3"] or c["unknown3"] else min(old,.5) if c["higher6"] or c["unknown6"] else min(old,1) if c["higher10"] or c["unknown10"] else old
        if new<old:affected.append({"id":k,"name":source[k]["n"],"oldDominance":old,"conservativeDominance":new,**c})
    report={"status":"comparison-only-pilot-not-live","massifMappingValid":massif_ok,"borderBoxes":coverage,"failedBoxes":failures,"externalComparators":len(external),"missingComparatorElevation":sum(e["ele"] is None for e in external.values()),"affectedDominance":len(affected),"comparisonRadiusKm":10,"coverageCertified":False,"limitations":["10 km neighbor checks in cached broad boxes; exact international border coverage remains uncertified.","No elevation from missing tags; unknown higher neighbors block confidence.","OSM live query snapshot differs from frozen catalogue; completeness not certified.","Massif list COG 2022; current commune code joins require audit. No production changes."]}
    write(a.out/"border-impact.json",affected);write(a.out/"report.json",report)
    print("CIMES_BORDER_PILOT",json.dumps(report,ensure_ascii=False),flush=True)
    if failures or not massif_ok:raise SystemExit("Incomplete massif or border evidence; cannot certify")
if __name__=="__main__":main()
