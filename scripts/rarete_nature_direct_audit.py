"""National staged sensitivity: natural heritage without containment bonuses.
First pass uses direct entity designations and the catalogue P31 snapshot.
Geometry matching is a separate evidence channel; never infer from a point.
Not a release gate or an earned-card migration.
"""
import argparse,collections,json,pathlib,re,time,urllib.request,urllib.parse,unicodedata
from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,qualified_summit,REVIEW_TYPES,FIXED
from rarete_atlas_staging import load,digest,write
from rarete_territoriale_simulation import L,distance,CENTRES
from shapely.geometry import Polygon
from shapely import make_valid
ROOTS={"Q5":"personne","Q1190554":"evenement","Q178561":"bataille","Q3839081":"catastrophe","Q484170":"commune","Q486972":"localite","Q355304":"cours-eau"}
KNOWN={"Q9259":("patrimoine-mondial",1.5),"Q1154112":("grand-site-de-france",1.5),"Q19656847":("reserve-naturelle-nationale",1.5)}
LABELS={"site classé":("site-classe",1.5),"site inscrit":("site-inscrit",.75),"cœur de parc national":("coeur-parc-national",1.5),"zone cœur de parc national":("coeur-parc-national",1.5)}
QID=re.compile(r"Q[1-9][0-9]*")
def qid(q):return isinstance(q,str) and bool(QID.fullmatch(q))
def norm(s):return " ".join(re.sub(r"[^a-z0-9]+"," ",unicodedata.normalize("NFKD",s.casefold()).encode("ascii","ignore").decode()).split())
def same_geometry(name,poly,protected_name,protected_poly):
    # Both polygons must describe the same named object, not simply overlap.
    # Require >=80% of BOTH footprints. Point-only and invalid shapes never qualify.
    if not name or norm(name)!=norm(protected_name) or not poly or not protected_poly:return False
    try:
        a=make_valid(Polygon(poly));b=make_valid(Polygon(protected_poly))
        if a.is_empty or b.is_empty or min(a.area,b.area)<=0:return False
        overlap=a.intersection(b).area
        return overlap/a.area>=.80 and overlap/b.area>=.80
    except Exception:return False
def protection_increment(p,amount):
    mh=1.5 if p.get("mh")==2 else .75 if p.get("mh")==1 else .5 if p.get("mho") else 0
    return max(0,amount-mh)
def family(p):
    if p.get("t2") in ("dune","cap","plage") or p.get("f")=="nature":return "nature"
    if p.get("c") in ("sommet","col"):return "sommets-cols"
    if p.get("f")=="patrimoine":return "patrimoine"
    return "autres"
def invalid_roots(p,roots):
    # The current named-place catalogue is not a municipality/river collection.
    # A legitimate river or settlement card, if introduced, is not automatically
    # treated as a mismatch. Unknown categories require separate review.
    roots=set(roots)
    if p.get("c") in ("commune","localite","ville","village","quartier"):roots-={"commune","localite"}
    if p.get("c") in ("riviere","fleuve","cours_eau","cours-deau","ruisseau"):roots.discard("cours-eau")
    return roots
def sparql(query):
    url="https://query.wikidata.org/sparql?"+urllib.parse.urlencode({"query":query,"format":"json"})
    request=urllib.request.Request(url,headers={"Accept":"application/sparql-results+json","User-Agent":"CIMES-catalogue-quality-audit/1.1 (https://github.com/AntoineRnd/cimes-donnees; public heritage audit)"})
    for i in range(3):
        try:
            with urllib.request.urlopen(request,timeout=60) as f:return json.load(f)["results"]["bindings"]
        except Exception as e:
            print("NATURE_QUERY_RETRY",str(e)[:160],flush=True)
            if i==2:raise
            time.sleep(5*(i+1))
def val(r,k):return r[k]["value"].rsplit("/",1)[-1]
def direct_evidence():
    # Resolve exact French designation labels, not fuzzy names or spatial containment.
    types=dict(KNOWN)
    label_query="SELECT DISTINCT ?type ?label WHERE { VALUES ?label { "+" ".join(json.dumps(k,ensure_ascii=False)+"@fr" for k in LABELS)+" } ?type rdfs:label ?label . }"
    resolved=collections.defaultdict(list)
    for r in sparql(label_query):
        q=val(r,"type");label=r["label"]["value"];resolved[label].append(q)
    # Ambiguous labels are review only; fixed IDs above have been independently identified.
    for label,qs in resolved.items():
        if len(set(qs))==1 and qid(qs[0]):types[qs[0]]=LABELS[label]
    rows=collections.defaultdict(list)
    for q,(kind,amount) in sorted(types.items()):
        # Global exact claims; intersect with the frozen catalogue offline.
        # P31 is used only for the national nature reserve as the protected object itself.
        properties=["P1435"]+ (["P10611"] if q=="Q1154112" else ["P31"] if q=="Q19656847" else [])
        for prop in properties:
            query=f"SELECT DISTINCT ?item WHERE {{ ?item wdt:{prop} wd:{q} . }}"
            for row in sparql(query):
                item=val(row,"item")
                if qid(item):rows[item].append({"designation":q,"property":prop,"kind":kind,"bonus":amount})
            time.sleep(.5)
    return rows,types,resolved
def snapshot_types(types):
    results={}
    roots=" ".join("wd:"+q for q in ROOTS)
    for i in range(0,len(types),60):
        batch=types[i:i+60]
        query="SELECT DISTINCT ?type ?root WHERE { VALUES ?type { "+" ".join("wd:"+q for q in batch)+" } OPTIONAL { VALUES ?root { "+roots+" } ?type wdt:P279* ?root . } }"
        rows=sparql(query);seen=set()
        for r in rows:
            t=val(r,"type");seen.add(t);results.setdefault(t,set())
            if "root" in r:results[t].add(ROOTS[val(r,"root")])
        assert seen==set(batch)
        time.sleep(.5)
    return results
def tests():
    a=[[0,0],[1,0],[1,1],[0,1],[0,0]]
    b=[[-10,-10],[10,-10],[10,10],[-10,10],[-10,-10]]
    assert same_geometry("Lac X",a,"Lac X",a)
    assert not same_geometry("Lac X",a,"Lac X",b)
    assert not same_geometry("Sommet X",a,"Massif X",a)
    assert not same_geometry("Lac X",None,"Lac X",a)
    assert protection_increment({"mh":2},1.5)==0
    assert protection_increment({"mh":1},1.5)==.75
    assert protection_increment({},.75)==.75
    assert invalid_roots({"c":"cascade"},{"cours-eau","commune"})=={"cours-eau","commune"}
    assert not invalid_roots({"c":"riviere"},{"cours-eau"})
def main():
    tests()
    a=argparse.ArgumentParser()
    a.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));a.add_argument("--candidate",type=pathlib.Path,required=True);a.add_argument("--out",type=pathlib.Path,required=True)
    a=a.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    assert not a.out.resolve().is_relative_to(a.source.resolve())
    source,_,_,conflicts=load(a.source);assert not conflicts
    base=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text());assert digest(base)==BASE
    before=json.loads((a.candidate/"rarity-candidate-reviewed-not-live.json").read_text())
    assert len(before)==181741 and set(before)==set(base) and digest(before)=="0988367b065072ee8f50bab177e0279226aa259c883888160708020d4e858713"
    scored,type_base,bonus,_=historical_scores(source,base)
    by_type=collections.Counter();by_q=collections.defaultdict(list)
    for k in before:
        p=source[k]
        if qid(p.get("wd")):by_q[p["wd"]].append(k)
        if qid(p.get("p31")):by_type[p["p31"]]+=1
    print("CIMES_NATURE_SCOPE",json.dumps({"places":len(before),"qids":len(by_q),"catalogueP31Types":len(by_type),"catalogueP31Places":sum(by_type.values()),"polygonPlaces":sum(bool(source[k].get("poly")) for k in before)}),flush=True)
    ancestry=snapshot_types(sorted(by_type))
    direct,designations,resolved=direct_evidence()
    write(a.out/"direct-protection-evidence.json",dict(direct))
    write(a.out/"p31-ancestry.json",{k:sorted(v) for k,v in ancestry.items()})
    after_type=dict(before);after=dict(before);mismatches=[];protections=[];hold=[]
    for k in sorted(before):
        p=dict(source[k]);q=p.get("wd")
        if k in REVIEW_TYPES:p["c"],p["t2"]=REVIEW_TYPES[k]
        roots=invalid_roots(p,ancestry.get(p.get("p31"),set()))
        old=L.index(before[k])
        if roots:
            p.update(sl=0,wd=None,wp=None,wikipedia=None)
            score=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base),3)
            cap=max(int(qualified_summit(p)),2 if score>=4.25 and not scored[k]["gen"] else 1 if score>=2 else 0)
            after_type[k]=L[min(old,cap)]
            mismatches.append({"id":k,"name":p["n"],"qid":q,"p31":p.get("p31"),"roots":sorted(roots),"before":before[k],"after":after_type[k]})
        after[k]=after_type[k]
        ev=direct.get(q,[])
        if not ev:continue
        # Reject mismatched/missing types and repeated QID associations pending
        # identity review. No inheritance from a related site or containing zone.
        if roots or not qid(p.get("p31")) or len(by_q[q])!=1:
            hold.append({"id":k,"name":p["n"],"qid":q,"reason":"invalid-or-unverified-object-identity","evidence":ev})
            continue
        amount=max(e["bonus"] for e in ev)
        inc=protection_increment(p,amount)
        score=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base)+inc,3)
        level=2 if score>=4.25 and not scored[k]["gen"] else 1 if score>=2 else 0
        after[k]=L[max(L.index(after_type[k]),level)] if inc else after_type[k]
        protections.append({"id":k,"name":p["n"],"qid":q,"family":family(p),"evidence":ev,"increment":inc,"score":score,"before":before[k],"afterType":after_type[k],"after":after[k]})
    def summary(ids):
        ids=list(ids);n=len(ids)
        return {"total":n,**{label:{"counts":[sum(m[k]==v for k in ids) for v in L],"pct":[round(sum(m[k]==v for k in ids)*100/n,3) if n else 0 for v in L]} for label,m in (("before",before),("typeOnly",after_type),("directProtection",after))}}
    areas={};centers={**CENTRES,**{k:v[0] for k,v in FIXED.items()},"Biviers":(45.236,5.804),"Saint-Véran":(44.702,6.868)}
    for city,xy in centers.items():
        near=[(k,distance(source[k],xy)) for k in before if abs(source[k]["lat"]-xy[0])<.13 and abs(source[k]["lon"]-xy[1])<.22]
        areas[city]={str(r):summary(k for k,d in near if d<=r) for r in (4,8,12)}
    groups={f:summary(k for k in before if family(source[k])==f) for f in ("nature","sommets-cols","patrimoine","autres")}
    report={"status":"partial-evidence-simulation-not-live","candidateSha256":digest(before),"national":summary(before),"families":groups,"areas":areas,"directProtectionRows":len(protections),"heldIdentityRows":len(hold),"mismatchedTypes":len(mismatches),"typeChanges":sum(before[k]!=after_type[k] for k in before),"protectionChanges":sum(after_type[k]!=after[k] for k in before),"designationTypes":designations,"resolvedLabels":resolved,"missingDesignationLabels":sorted(set(LABELS)-set(resolved)),"limitations":["P31 catalogue snapshot may contain only one type; national multi-type audit remains necessary.","Direct P1435/P10611 or reserve P31 evidence only. Official polygon sources not ingested; containment never qualifies.","Biviers and Saint-Véran centers approximate; distances geodesic, not CW5 certified.","No changes to earned cards or production. Not a complete protection inventory."]}
    write(a.out/"report.json",report);write(a.out/"type-mismatches.json",mismatches);write(a.out/"direct-protection-rows.json",protections);write(a.out/"held-identity.json",hold)
    write(a.out/"candidate-direct-evidence-not-live.json",after)
    print("CIMES_NATURE_NATIONAL",json.dumps({k:report[k] for k in ("national","families","directProtectionRows","heldIdentityRows","mismatchedTypes","typeChanges","protectionChanges","missingDesignationLabels")},ensure_ascii=False),flush=True)
    print("CIMES_NATURE_GRENOBLE",json.dumps(areas["Grenoble"],ensure_ascii=False),flush=True)
if __name__=="__main__":main()
