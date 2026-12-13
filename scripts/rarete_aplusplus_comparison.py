"""Comparaison A++ non publiée. Same frozen inventory, national rules only.
Historical baseline is the saved corrected mapping, not a reconstruction of its score.
Geodesic radii are catalogue inventories, not certified walking catchments.
"""
import argparse,collections,csv,json,math,pathlib,re,urllib.parse,urllib.request
from rarete_territoriale_simulation import L,named,summit,classify,promotion_evidence,distance,WIT,GEN_ALL
from rarete_atlas_staging import load,digest,eligible,write
BASE="a791d77f1e0999fad00aa5ffd632ef030ca6880b457f1b5940d42c38fbf1702a"
APLUS="6f7f427f1923f7cfacfb1033d66156622956fe9d5682810e01074db09adea039"
DIRECTORY="https://api-lannuaire.service-public.gouv.fr/api/explore/v2.1/catalog/datasets/api-lannuaire-administration/records"
# Four exact physical DILA addresses from the previously frozen CW5 reference fixture.
FIXED={
 "Lyon":((45.7676905,4.8353706),"Mairie - Lyon - Mairie centrale","e9574875-e653-40e2-bba1-1f4fd55ddcd0"),
 "Paris":((48.857019,2.352848),"Mairie - Paris - Hôtel-de-Ville","34506f20-cf20-4c08-a9de-e56e680aa5ec"),
 "Grenoble":((45.18663,5.73631),"Mairie - Grenoble","f4a6cd55-a127-4501-8f71-48f90b2aaf8f"),
 "Bésayes":((44.9652,5.07783),"Mairie - Bésayes","56041f12-5e45-47e6-ba5a-cf7003909cf2"),
}
# Saint-Véran is fixed before scoring, for a high-alpine sensitivity check.
NEW={"Nantes":"Mairie - Nantes","Tourcoing":"Mairie - Tourcoing","Biviers":"Mairie - Biviers","Saint-Véran":"Mairie - Saint-Véran"}
def decode(o):
    if isinstance(o,str):
        try:return decode(json.loads(o))
        except (ValueError,TypeError):return []
    if isinstance(o,list):return [a for v in o for a in decode(v)]
    if isinstance(o,dict):
        if "latitude" in o and "longitude" in o:return [o]
        return [a for v in o.values() for a in decode(v)]
    return []
def centers():
    out={k:{"center":list(v[0]),"nom":v[1],"uuid":v[2],"source":"CW5 frozen DILA reference 49129731123"} for k,v in FIXED.items()}
    for k,nom in NEW.items():
        url=DIRECTORY+"?"+urllib.parse.urlencode({"where":"nom = "+json.dumps(nom,ensure_ascii=False),"limit":20})
        with urllib.request.urlopen(url,timeout=30) as f:j=json.load(f)
        rows=[r for r in j["results"] if r.get("nom")==nom]
        coords=set()
        for row in rows:
            for a in decode(row):
                if a.get("type_adresse")!="Adresse":continue
                try:y,x=float(a["latitude"]),float(a["longitude"])
                except (ValueError,TypeError):continue
                if 41<=y<=52 and -6<=x<=10:coords.add((y,x))
        if len(coords)!=1:raise ValueError(f"{nom}: {len(coords)} unique physical-address coordinates; no centroid fallback")
        out[k]={"center":list(next(iter(coords))),"nom":nom,"source":url}
    return out
def significant_summit(p):
    # Sensitivity only, not a final rule. Missing altitude/prominence is not evidence.
    if not summit(p):return False
    def number(x):
        try:
            v=float(x);return v if math.isfinite(v) else -1
        except (ValueError,TypeError):return -1
    return bool(re.fullmatch(r"Q[1-9][0-9]*",str(p.get("wd") or ""))) or number(p.get("ele"))>=2000 or number(p.get("prominence"))>=150
def classify_new(p,old,limited=False):
    floor=1 if (significant_summit(p) if limited else summit(p)) else 0
    historical=max(old,floor)
    # Strict national evidence: preserve the historical exceptionals, require
    # corroborating visibility for new classified-monument promotions.
    ev=promotion_evidence(p,0)
    strong=bool(ev and (ev!="monument-historique-classe" or (p.get("sl") or 0)>=2))
    intermediate=2 if strong else historical
    return historical,intermediate
def summarize(items,maps,source):
    out={"total":len(items),"named_summits":sum(summit(source[k]) for k in items)}
    for label,m in maps.items():
        c=[sum(m[k]==i for k in items) for i in range(3)]
        summits=[sum(m[k]==i and summit(source[k]) for k in items) for i in range(3)]
        out[label]={"counts":c,"percent":[round(v*100/len(items),2) if items else 0 for v in c],"summit_counts":summits}
    return out
def main():
    a=argparse.ArgumentParser();a.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));a.add_argument("--out",type=pathlib.Path,required=True);a.add_argument("--territory-delivery",type=pathlib.Path,required=True);a=a.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    source,versions,_,conflicts=load(a.source);assert not conflicts
    base=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text())
    assert digest(base)==BASE and set(base)=={k for k,p in source.items() if named(p)}
    ap={k:L[classify(source[k],L.index(v))[5]] for k,v in base.items()};assert digest(ap)==APLUS
    ids=sorted(k for k in base if eligible(source[k]));assert len(ids)==181741
    maps={n:{} for n in ("Aplus","historical_baseline","Aplusplus_historical","Aplusplus_intermediate","historical_limited_summit","intermediate_limited_summit")}
    for k in ids:
        p=source[k];old=L.index(base[k])
        h,i=classify_new(p,old);hl,il=classify_new(p,old,True)
        for label,value in zip(maps,(L.index(ap[k]),old,h,i,hl,il)):maps[label][k]=value
    national=summarize(ids,maps,source)
    print("APLUSPLUS_NATIONAL",json.dumps(national,ensure_ascii=False),flush=True)
    # All municipal coordinates are fixed independently before local outcomes.
    sites=centers()
    write(a.out/"mairies.json",sites)
    areas={}
    for city,site in sites.items():
        xy=site["center"];near=[(k,distance(source[k],xy)) for k in ids if abs(source[k]["lat"]-xy[0])<.12 and abs(source[k]["lon"]-xy[1])<.20]
        areas[city]={}
        for radius in (4,8,12):
            local=[k for k,d in near if d<=radius]
            row=summarize(local,maps,source);areas[city][str(radius)]=row
            print("APLUSPLUS_RADIUS",json.dumps({"city":city,"radius":radius,**row},ensure_ascii=False),flush=True)
    # Exact original raw score is not present in the saved mapping.
    # Produce a clearly labeled evidence-ranked shortlist, not a false score.
    nantes=sites["Nantes"]["center"]
    manifest=json.loads((a.territory_delivery/"manifest.json").read_text())
    assert manifest["rarity_sha256"]==APLUS and manifest["catalogue_versions"]==versions
    shard=json.loads((a.territory_delivery/"territories/44.json").read_text())
    assert digest(shard)==manifest["territory_shards"]["44"]["sha256"] and shard["release"]==manifest["release"]
    pool=shard["territories"]["44109"]["ids"][0]
    assert len(pool)==267 and len(set(pool))==267 and all(maps["Aplus"][k]==0 for k in pool)
    def rank(k):
        p=source[k];return (-(p.get("mh") or 0),-(p.get("sl") or 0),-bool(p.get("wd")),distance(p,nantes),k)
    rows=[{"id":k,"name":source[k]["n"],"category":source[k].get("c"),"mh":source[k].get("mh",0),"sl":source[k].get("sl",0),"wd":source[k].get("wd"),"distance_km":round(distance(source[k],nantes),3),"status":"manual-review-required"} for k in sorted(pool,key=rank)[:30]]
    write(a.out/"nantes-evidence-shortlist-commune.json",rows)
    witnesses=[{"id":k,"name":source[k]["n"],"rarities":{label:L[m[k]] for label,m in maps.items()}} for k in ids if source[k]["n"] in WIT]
    report={"status":"simulation-not-live","baseline_sha":BASE,"aplus_sha":APLUS,"national":national,"areas":areas,"witnesses":witnesses,"nantes_shortlist":rows,"limitations":["No forced quota, no municipality cap","Historical mapping replay, not reconstructed raw score","Intermediate strict evidence with MH2 plus >=2 languages; indicative, no calibrated target","Summit sensitivity WD or elevation >=2000m or prominence >=150m; thresholds exploratory, missing values not evidence","Distances as the crow flies, not CW5 certified","Nantes shortlist is evidence-ranked within the administrative commune, not exact original-score ranking or completed manual audit","No acquired rarity migration and no publication"]}
    write(a.out/"report.json",report)
    for row in rows:print("APLUSPLUS_NANTES_REVIEW",json.dumps(row,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
