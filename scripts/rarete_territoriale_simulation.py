#!/usr/bin/env python3
"""Read-only comparison on the pinned enriched catalogue. Never publish rarity shards."""
import argparse, collections, csv, hashlib, json, math, pathlib, re
L=("classique","remarquable","exceptionnelle")
V=("actuel","A_plancher_sommets","B8_equilibre","B7_sensibilite")
CENTRES={"Grenoble":(45.1885,5.7245),"Paris":(48.8566,2.3522),"Lyon":(45.7640,4.8357),"Quimper":(47.9982,-4.0972),"Arcachon":(44.658,-1.168),"Les Villages Voveens":(48.2718,1.599),"Besayes":(44.956,5.071)}
GEN=re.compile(r"^(?:(?:le|la|les|un|une)\s+)?(?:(?:petit|petite|grand|grande|ancien|ancienne)\s+)?(?:sommet|pic|mont|col|belv[ée]d[èe]re|point de vue|rocher|cr[eê]te|aiguille)$",re.I)
WIT=set("Tour Eiffel|Fort de la Bastille|Moucherotte|Mont Jalla|Mont Rachais|Dent de Crolles|Chamechaude|Château de Serviantin|Château de Sassenage|Fort du Mûrier|Château de Bon Repos|Musée de Grenoble|Tour Perret|Dune du Pilat|Mont Saint-Michel|Château de Chambord|Palais des Papes|Pont du Gard|Cité de Carcassonne|Cathédrale Notre-Dame de Paris|Basilique du Sacré-Cœur".split("|"))
def named(p):return not p.get("unnamed") and bool((p.get("n") or "").strip())
def summit(p):return named(p) and p.get("c")=="sommet" and p.get("t2") not in ("dune","cap") and not GEN.fullmatch(p["n"].strip())
def classify(p,old):
    if not named(p):return (0,0,0,0)
    a=max(old,1) if summit(p) else old
    def balance(threshold):
        sl=p.get("sl") or 0
        b=1 if old==2 and not (sl>=5 or (p.get("mh")==2 and sl>=2)) else a
        if summit(p) and sl>=threshold:b=2
        if p.get("t2")=="musee" and sl>=12:b=2
        return b
    return (old,a,balance(8),balance(7))
def tests():
    assert classify({"c":"sommet","n":"Mont Jalla","ele":635,"sl":1},0)==(0,1,1,1)
    assert classify({"c":"sommet","n":"Moucherotte","sl":7},1)==(1,1,1,2)
    assert classify({"c":"sommet","n":"Sommet"},0)==(0,0,0,0)
    assert classify({"c":"sommet","n":"Dune du Pilat","t2":"dune","sl":15},2)==(2,2,2,2)
    assert classify({"c":"chateau","n":"Château de Serviantin","sl":1,"mh":1},2)==(2,2,1,1)
    assert classify({"c":"monument","n":"Musée de Grenoble","t2":"musee","sl":15},1)==(1,1,2,2)
    assert classify({"c":"sommet","n":"X","unnamed":True},0)==(0,0,0,0)
    assert classify({"c":"fort","n":"Fort de la Bastille","sl":7},2)==(2,2,2,2)
def distance(p,q):
    lat,lon=map(math.radians,(p["lat"],p["lon"]));a,b=map(math.radians,q)
    v=math.sin((lat-a)/2)**2+math.cos(lat)*math.cos(a)*math.sin((lon-b)/2)**2
    return 6371*2*math.asin(math.sqrt(min(1,v)))
def summary(rows):
    n=len(rows);out={"total":n,"sans_nom":sum(not named(p) for p,r in rows),"sommets_nommes":sum(summit(p) for p,r in rows),"cavites_a_qualifier":sum(p.get("c")=="grotte" for p,r in rows)}
    for i,k in enumerate(V):
        c=collections.Counter(r[i] for p,r in rows)
        out[k]={L[j]:{"n":c[j],"pct":round(100*c[j]/n,2) if n else 0} for j in range(3)}
        out[k]["promotions"]=sum(r[i]>r[0] for p,r in rows)
        out[k]["retrogradations"]=sum(r[i]<r[0] for p,r in rows)
    return out
def record(p,r):
    return {"id":p["id"],"nom":p.get("n"),"categorie":p.get("c"),"region":p["region"],"sl":p.get("sl",0),"mh":p.get("mh",0),**{k:L[r[i]] for i,k in enumerate(V)}}
def main():
    tests()
    ap=argparse.ArgumentParser();ap.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));ap.add_argument("--out",type=pathlib.Path,required=True);a=ap.parse_args()
    assert not a.out.resolve().is_relative_to(a.source.resolve())
    baseline=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text())
    digest=hashlib.sha256(json.dumps(baseline,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    assert digest=="a791d77f1e0999fad00aa5ffd632ef030ca6880b457f1b5940d42c38fbf1702a",digest
    entries={}
    for f in sorted(a.source.glob("*/lieux/*.json")):
        if f.name=="index.json":continue
        for p in json.loads(f.read_text())["elements"]:entries.setdefault(p["id"],{**p,"region":f.parent.parent.name})
    assert len(entries)==185299,len(entries)
    assert set(baseline)=={p["id"] for p in entries.values() if named(p)}
    rows=[(p,classify(p,L.index(baseline.get(p["id"],"classique")))) for p in entries.values()]
    assert all(r[1]>=r[0] for p,r in rows)
    assert all(r[1]>=1 for p,r in rows if summit(p))
    regions=collections.defaultdict(list);cities={k:[] for k in CENTRES}
    for p,r in rows:
        regions[p["region"]].append((p,r))
        for k,q in CENTRES.items():
            if abs(p["lat"]-q[0])<.12 and abs(p["lon"]-q[1])<.20 and distance(p,q)<=12:cities[k].append((p,r))
    report={"status":"simulation-not-live","baseline_sha256":digest,"radius_km":12,"radius_type":"geodesic","limitations":["No measured ascent, prominence or pedestrian accessibility.","Named summit labels are provisional, not verified accessible destinations.","Wikipedia language count is a proxy for notability, not visitor appeal.","Existing earned rarities stay immutable; no app configuration change.","B variants are sensitivity tests, not approved replacements. The existing remarkable cap is intentionally relaxed for named summits."],"national":summary(rows),"named_national":summary([(p,r) for p,r in rows if named(p)]),"regions":{k:summary(v) for k,v in sorted(regions.items())},"cities":{k:summary(v) for k,v in cities.items()},"witnesses":[record(p,r) for p,r in rows if p.get("n") in WIT]}
    a.out.mkdir(parents=True,exist_ok=True)
    (a.out/"rapport.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    with (a.out/"comparaison-villes.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["ville","distance_km","id","nom","categorie","region","sl","mh",*V]);w.writeheader()
        for city,items in cities.items():
            for p,r in sorted(items,key=lambda x:distance(x[0],CENTRES[city])):w.writerow({"ville":city,"distance_km":round(distance(p,CENTRES[city]),2),**record(p,r)})
    print(json.dumps({"national":report["named_national"],"cities":report["cities"]},ensure_ascii=False))
if __name__=="__main__":main()
