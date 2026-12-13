"""Comparaison A++ non publiée. Same frozen inventory, national rules only.
Historical baseline is the saved corrected mapping, not a reconstruction of its score.
Geodesic radii are catalogue inventories, not certified walking catchments.
"""
import argparse,collections,csv,json,math,pathlib,re,urllib.parse,urllib.request,os,runpy,sys,tempfile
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
def qualified_summit(p):
    # No absolute elevation criterion for the additional floor. Preserve historical score.
    if not summit(p):return False
    try: prominence=float(p.get("prominence"))
    except (ValueError,TypeError): prominence=-1
    try: articles=int(p.get("sl") or 0)
    except (ValueError,TypeError): articles=0
    wikipedia=any(isinstance(p.get(k),str) and bool(p[k].strip()) for k in ("wp","wikipedia"))
    return bool(re.fullmatch(r"Q[1-9][0-9]*",str(p.get("wd") or ""))) or articles>0 or wikipedia or (math.isfinite(prominence) and prominence>=150)
def floor_tests():
    p={"n":"Pic Test","c":"sommet","ele":4200}
    assert not qualified_summit(p)
    assert qualified_summit({**p,"wd":"Q123"})
    assert qualified_summit({**p,"sl":1})
    assert qualified_summit({**p,"wikipedia":"fr:Pic Test"})
    assert qualified_summit({**p,"prominence":150})
    assert not qualified_summit({**p,"prominence":149.9})
    assert not qualified_summit({**p,"prominence":"nan"})
    assert not qualified_summit({**p,"n":"Sommet","wd":"Q123"})
    assert not qualified_summit({**p,"t2":"dune","wd":"Q123"})
def historical_scores(source,base):
    # Execute the actual December scorer in a temporary directory, never in the catalogue.
    script=pathlib.Path(__file__).with_name("rarete_finale.py").resolve()
    oldcwd=pathlib.Path.cwd(); oldargv=sys.argv[:]
    with tempfile.TemporaryDirectory() as td:
        try:
            os.chdir(td)
            pathlib.Path("catalogue-national.json").write_text(json.dumps([{**source[k],"reg":"replay"} for k in base],ensure_ascii=False))
            sys.argv=[str(script),"corrige"]
            ns=runpy.run_path(str(script))
            replay=json.loads(pathlib.Path("rarete-par-lieu-corrigee.json").read_text())
        finally:
            os.chdir(oldcwd);sys.argv=oldargv
    mismatches=[k for k in base if replay.get(k)!=base[k]]
    print("APLUSPLUS_HISTORICAL_REPLAY",json.dumps({"total":len(base),"mismatches":len(mismatches),"replay_digest":digest(replay),"expected":BASE}),flush=True)
    assert replay==base, f"Original scorer does not reproduce frozen assignments: {len(mismatches)} differences"
    rows={e["id"]:e for e in ns["P"]}
    return rows,ns["base"],ns["bonus"],ns["key"]
# Verified classification corrections, applied only in this staging simulation.
# Do not alter source catalogue or earned rarity registry.
REVIEW_TYPES={
    "w102099277":("eglise","culte"),
    "w52469222":("fontaine",None),
    "w72937686":("monument",None),
}
def ordinary_war_name(name):
    import unicodedata
    n=" ".join(unicodedata.normalize("NFKC",name).casefold().split())
    return any(n==v or n.startswith(v+" ") for v in ("monument aux morts","monument des morts","monument aux victimes de la guerre"))
def memorial_bonus(p,type_base):
    return int(p.get("t2")=="memorial" and p.get("c") in ("monument","curiosite","site") and type_base(p)==0 and (p.get("sl") or 0)>=3)
def memorial_tests():
    base=lambda p:0
    p={"t2":"memorial","c":"monument","sl":3}
    assert memorial_bonus(p,base)==1
    assert not memorial_bonus({**p,"sl":1},base)
    assert not memorial_bonus({**p,"sl":0},base)
    assert not memorial_bonus({**p,"c":"tour"},base)
    assert not memorial_bonus({**p,"t2":"sculpture"},base)
    assert not memorial_bonus(p,lambda p:0.5)
    assert ordinary_war_name("Monument aux Morts du 20 Août 1949")
    assert ordinary_war_name("MONUMENT AUX MORTS")
    assert not ordinary_war_name("Ossuaire de Douaumont")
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
    floor_tests();memorial_tests()
    assert not a.out.resolve().is_relative_to(a.source.resolve())
    a.out.mkdir(parents=True,exist_ok=True)
    source,versions,_,conflicts=load(a.source);assert not conflicts
    base=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text())
    assert digest(base)==BASE and set(base)=={k for k,p in source.items() if named(p)}
    metadata=json.loads((a.source/"rarete/rarete-nationale-corrigee.json").read_text())
    assert metadata["version"]=="2026-12-10" and metadata["repartition"]["exceptionnelle"]["lieux"]==5173
    scored,type_base,bonus,score_key=historical_scores(source,base)
    ap={k:L[classify(source[k],L.index(v))[5]] for k,v in base.items()};assert digest(ap)==APLUS
    ids=sorted(k for k in base if eligible(source[k]));assert len(ids)==181741
    maps={n:{} for n in ("Aplus","historical_baseline","Aplusplus_historical","Aplusplus_intermediate","historical_limited_summit","intermediate_limited_summit","historical_qualified_summit","historical_qualified_memorial")}
    for k in ids:
        p=source[k];old=L.index(base[k])
        h,i=classify_new(p,old);hl,il=classify_new(p,old,True)
        for label,value in zip(maps,(L.index(ap[k]),old,h,i,hl,il,max(old,int(qualified_summit(p))))):maps[label][k]=value
    assert all(v>=L.index(base[k]) and (v==2)==(base[k]=="exceptionnelle") for k,v in maps["historical_qualified_summit"].items())
    # Targeted promotion-only simulation: retain frozen assignments and selected summit floor.
    # Also replay the historical capped ranking separately to quantify possible displacements.
    changed_scores={k:round(scored[k]["sc"]+memorial_bonus(source[k],type_base),3) for k in ids}
    touched=[k for k in ids if changed_scores[k]!=scored[k]["sc"]]
    for k in ids:
        old=maps["historical_qualified_summit"][k];new=old
        if changed_scores[k]!=scored[k]["sc"]:
            new=max(old,2 if changed_scores[k]>=4.25 and not scored[k]["gen"] else 1 if changed_scores[k]>=2 else 0)
        maps["historical_qualified_memorial"][k]=new
    reranked=sorted(ids,key=lambda k:score_key({**scored[k],"sc":changed_scores[k]}),reverse=True)
    exceptional=set(k for k in reranked if not scored[k]["gen"] and changed_scores[k]>=4.25)
    exceptional=set(k for k in reranked if k in exceptional) if len(exceptional)<=int(len(ids)*.05) else set([k for k in reranked if k in exceptional][:int(len(ids)*.05)])
    remarkable=set([k for k in reranked if k not in exceptional and changed_scores[k]>=2][:int(len(ids)*.20)])
    ranked={k:max(2 if k in exceptional else 1 if k in remarkable else 0,int(qualified_summit(source[k]))) for k in ids}
    prev=maps["historical_qualified_summit"];cand=maps["historical_qualified_memorial"]
    ordinary_ids=[k for k in ids if source[k].get("t2")=="memorial" and ordinary_war_name(source[k]["n"])]
    def memrow(k):
        p=source[k];return {"id":k,"name":p["n"],"category":p.get("c"),"subtype":p.get("t2"),"sl":p.get("sl",0),"mh":p.get("mh",0),"wd":p.get("wd"),"score_before":scored[k]["sc"],"score_after":changed_scores[k],"before":L[prev[k]],"after":L[cand[k]],"capped_after":L[ranked[k]],"ordinary_name":ordinary_war_name(p["n"])}
    promoted=[k for k in ids if cand[k]>prev[k]]
    touched_set=set(touched);ordinary_set=set(ordinary_ids)
    assert all(k in touched for k in promoted)
    assert all(cand[k]==prev[k] for k in ordinary_ids if (source[k].get("sl") or 0)<3)
    assert all(cand[k]>=prev[k] for k in ids)
    memorial_report={"score_changes":len(touched),"rarity_promotions":len(promoted),"promotion_types":dict(collections.Counter(L[prev[k]]+"->"+L[cand[k]] for k in promoted)),"ordinary_name_count":len(ordinary_ids),"ordinary_name_promotions":[memrow(k) for k in promoted if k in ordinary_set],"capped_ranking":{"promotions":sum(ranked[k]>prev[k] for k in ids),"demotions":sum(ranked[k]<prev[k] for k in ids),"unrelated_demotions":sum(ranked[k]<prev[k] and k not in touched_set for k in ids),"counts":[sum(v==i for v in ranked.values()) for i in range(3)]}}
    print("APLUSPLUS_MEMORIAL_NATIONAL",json.dumps(memorial_report,ensure_ascii=False),flush=True)
    for k in promoted:print("APLUSPLUS_MEMORIAL_PROMOTION",json.dumps(memrow(k),ensure_ascii=False),flush=True)
    write(a.out/"memorial-score-changes.json",[memrow(k) for k in touched])
    # Third variant: rectify verified source subtypes, rerun the same national
    # thresholds locally, and retain every historical assignment.
    reviewed=dict(cand)
    type_review=[]
    for k,(category,subtype) in REVIEW_TYPES.items():
        p=source[k];assert p.get("t2")=="memorial"
        revised={**p,"c":category,"t2":subtype}
        score=round(type_base(revised)+bonus(revised)+memorial_bonus(revised,type_base),3)
        reviewed[k]=max(prev[k],2 if score>=4.25 and not scored[k]["gen"] else 1 if score>=2 else 0)
        row={"id":k,"name":p["n"],"oldCategory":p["c"],"oldSubtype":p.get("t2"),"newCategory":category,"newSubtype":subtype,"historicalScore":scored[k]["sc"],"reviewedScore":score,"previousCandidate":L[cand[k]],"reviewedRarity":L[reviewed[k]]}
        type_review.append(row);print("APLUSPLUS_TYPE_REVIEW",json.dumps(row,ensure_ascii=False),flush=True)
    # Manual evidence audit: Q3149837 represents the 1949 forest fire, not
    # the physical memorial. Its sitelinks cannot justify an automatic bonus.
    # Preserve the frozen baseline; quarantine this promotion, not the place.
    bad_id="n2347699195"
    assert source[bad_id].get("wd")=="Q3149837" and prev[bad_id]==0
    reviewed[bad_id]=prev[bad_id]
    evidence_review=[
        {"id":bad_id,"wd":"Q3149837","decision":"hold-promotion","reason":"Wikidata entity is an event, not the mapped memorial","source":"https://www.wikidata.org/wiki/Q3149837"},
        {"id":"n672196622","wd":"Q3323281","decision":"retain-remarkable","reason":"Entity describes the physical Arcachon monument, listed as historic monument","source":"https://www.wikidata.org/wiki/Q3323281"},
        {"id":"w122113211","wd":"Q2873119","decision":"retain-remarkable","reason":"Protected monument-ossuary identified by official heritage notice","source":"https://pop.culture.gouv.fr/notice/merimee/PA00132958"}
    ]
    memorial_report["manual_evidence_review"]=evidence_review
    print("APLUSPLUS_MEMORIAL_EVIDENCE",json.dumps(evidence_review,ensure_ascii=False),flush=True)
    maps["historical_qualified_memorial_reviewed"]=reviewed
    # Export candidate assignments for inspection only, never under enrichi/.
    candidate={k:L[reviewed[k]] for k in ids}
    assert set(candidate)==set(base)
    assert all(L.index(candidate[k])>=L.index(base[k]) for k in base)
    write(a.out/"rarity-candidate-reviewed-not-live.json",candidate)
    write(a.out/"rarity-candidate-reviewed-manifest.json",{"status":"candidate-not-approved-not-live","baselineSha256":BASE,"candidateSha256":digest(candidate),"total":len(candidate),"counts":dict(collections.Counter(candidate.values())),"reviewedChanges":sum(candidate[k]!=base[k] for k in base),"manualEvidenceReview":evidence_review})

    assert all(reviewed[k]>=prev[k] for k in ids)
    # All newly promoted names with a war memorial label are listed, not
    # automatically rejected: nationally significant sites need manual review.
    memorial_report["reviewed_types"]=type_review
    memorial_report["war_name_promotions_manual_review"]=[memrow(k) for k in promoted if ordinary_war_name(source[k]["n"])]
    memorial_report["reviewed_promotions"]=sum(reviewed[k]>prev[k] for k in ids)
    print("APLUSPLUS_MEMORIAL_REVIEW",json.dumps({k:memorial_report[k] for k in ("reviewed_types","war_name_promotions_manual_review","reviewed_promotions")},ensure_ascii=False),flush=True)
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
    # Exact December scores reconstructed and verified against every frozen assignment.
    # Retain earlier evidence ranking for comparability; additionally rank by actual score.
    nantes=sites["Nantes"]["center"]
    manifest=json.loads((a.territory_delivery/"manifest.json").read_text())
    assert manifest["rarity_sha256"]==APLUS and manifest["catalogue_versions"]==versions
    shard=json.loads((a.territory_delivery/"territories/44.json").read_text())
    assert digest(shard)==manifest["territory_shards"]["44"]["sha256"] and shard["release"]==manifest["release"]
    municipal_ids=[k for group in shard["territories"]["44109"]["ids"] for k in group]
    memorial_report["nantes_commune"]={"score_changes":sum(k in touched_set for k in municipal_ids),"promotions":[memrow(k) for k in municipal_ids if cand[k]>prev[k]],"targets":[memrow(k) for k in ("a7757147","n2610958611") if k in cand]}
    print("APLUSPLUS_MEMORIAL_NANTES",json.dumps(memorial_report["nantes_commune"],ensure_ascii=False),flush=True)
    pool=shard["territories"]["44109"]["ids"][0]
    assert len(pool)==267 and len(set(pool))==267 and all(maps["Aplus"][k]==0 for k in pool)
    def rank(k):
        p=source[k];return (-(p.get("mh") or 0),-(p.get("sl") or 0),-bool(p.get("wd")),distance(p,nantes),k)
    rows=[{"id":k,"name":source[k]["n"],"category":source[k].get("c"),"mh":source[k].get("mh",0),"sl":source[k].get("sl",0),"wd":source[k].get("wd"),"distance_km":round(distance(source[k],nantes),3),"status":"manual-review-required"} for k in sorted(pool,key=rank)[:30]]
    write(a.out/"nantes-evidence-shortlist-commune.json",rows)
    cutoff=min(scored[k]["sc"] for k in base if base[k]=="remarquable")
    def audit(k):
        p=source[k]; e=scored[k]; b=type_base(e); hb=1.5 if e.get("mh")==2 else .75 if e.get("mh")==1 else .5 if e.get("mho") else 0
        return {"id":k,"name":p["n"],"category":p.get("c"),"subtype":p.get("t2"),"mh":p.get("mh"),"mho":p.get("mho"),"sl":p.get("sl"),"wd":p.get("wd"),"base_points":b,"mh_bonus":hb,"wikipedia_bonus":round(bonus(e)-hb,6),"score":e["sc"],"generic":e["gen"],"historical":base[k],"remarkable_cutoff":cutoff,"candidate":L[maps["historical_qualified_summit"][k]],"status":"manual-review-required"}
    exact_rows=[audit(k) for k in sorted(pool,key=lambda k:score_key(scored[k]),reverse=True)[:30]]
    targets=[audit(k) for k in ("a7757147","n2610958611","n1217432889","a15821377") if k in base]
    assert len(targets)==4
    for row in targets:print("APLUSPLUS_NANTES_TARGET",json.dumps(row,ensure_ascii=False),flush=True)
    for row in exact_rows:print("APLUSPLUS_NANTES_EXACT",json.dumps(row,ensure_ascii=False),flush=True)
    write(a.out/"nantes-exact-score-shortlist.json",exact_rows)
    witnesses=[{"id":k,"name":source[k]["n"],"rarities":{label:L[m[k]] for label,m in maps.items()}} for k in ids if source[k]["n"] in WIT or source[k]["n"] in metadata["temoins"]]
    witness_checks={}
    for name,expected in metadata["temoins"].items():
        matches=[w for w in witnesses if w["name"]==name]
        witness_checks[name]={"expected":expected,"matches":matches,"matching_ids":sum(w["rarities"]["historical_qualified_summit"]==expected for w in matches),"nonmatching_ids":sum(w["rarities"]["historical_qualified_summit"]!=expected for w in matches)}
        print("APLUSPLUS_WITNESS",json.dumps({"name":name,**witness_checks[name]},ensure_ascii=False),flush=True)
    assert all(w["matching_ids"]>0 for w in witness_checks.values()), "Missing or inconsistent historical witness"
    # Exact ID-level difference for the selected candidate, staging only.
    changes=[{"id":k,"name":source[k]["n"],"old":base[k],"new":L[maps["historical_qualified_summit"][k]]} for k in ids if maps["historical_qualified_summit"][k]!=L.index(base[k])]
    write(a.out/"qualified-summit-changes.json",changes)
    report={"status":"simulation-not-live","baseline_sha":BASE,"aplus_sha":APLUS,"national":national,"areas":areas,"witnesses":witnesses,"nantes_shortlist":rows,"nantes_exact_score_shortlist":exact_rows,"nantes_targets":targets,"historical_witness_checks":witness_checks,"historical_remarkable_cutoff":cutoff,"qualified_summit_changes":len(changes),"memorial_simulation":memorial_report,"limitations":["No forced quota, no municipality cap","Original historical scoring script replay verified against every saved assignment; historical ranking caps retained","Intermediate strict evidence with MH2 plus >=2 languages; indicative, no calibrated target","Selected additional summit floor: Wikidata or Wikipedia or known prominence >=150m; no absolute elevation criterion for floor; historical score itself retains its elevation component","Distances as the crow flies, not CW5 certified","Nantes includes both evidence-ranked and exact historical-score top 30; no manual promotion or publication","Memorial simulation compares targeted promotion-only against historical capped reranking; ordinary-name flag is a review heuristic, not a verified semantic classification","No acquired rarity migration and no publication"]}
    write(a.out/"report.json",report)
    for row in rows:print("APLUSPLUS_NANTES_REVIEW",json.dumps(row,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
