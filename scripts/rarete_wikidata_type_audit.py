"""Read-only Wikidata type audit for the reviewed A++ candidate.
Positive P31/P279 ancestry evidence only; failed/unknown queries are not negatives.
All output is staging, never a published or earned-rarity migration.
"""
import argparse,collections,json,math,pathlib,re,time,urllib.parse,urllib.request
from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,qualified_summit,REVIEW_TYPES
from rarete_atlas_staging import load,digest,write
from rarete_territoriale_simulation import L,named,summit
ROOTS={"Q5":"personne","Q1190554":"evenement","Q178561":"bataille","Q3839081":"catastrophe"}
ENDPOINT="https://query.wikidata.org/sparql"
QID=re.compile(r"Q[1-9][0-9]*")
def qid(value):
    return value if isinstance(value,str) and QID.fullmatch(value) else None
def lookup(qids):
    # Return every requested item even if it has no P31. Keep direct type and
    # matched root together; no inference from a name or label.
    query="""SELECT DISTINCT ?item ?type ?root WHERE {
      VALUES ?item { %s }
      OPTIONAL { ?item wdt:P31 ?type .
        OPTIONAL { VALUES ?root { %s } ?type wdt:P279* ?root . }
      }
    }"""%(" ".join("wd:"+q for q in qids)," ".join("wd:"+q for q in ROOTS))
    req=urllib.request.Request(ENDPOINT+"?"+urllib.parse.urlencode({"query":query,"format":"json"}),headers={"Accept":"application/sparql-results+json","User-Agent":"CIMES-catalogue-quality-audit/1.0 (https://github.com/AntoineRnd/cimes-donnees; public Wikidata type validation)"})
    with urllib.request.urlopen(req,timeout=65) as f: data=json.load(f)
    result={q:{"types":set(),"matches":set()} for q in qids}
    seen=set()
    for row in data["results"]["bindings"]:
        q=row["item"]["value"].rsplit("/",1)[-1]
        if q not in result:raise ValueError("Unexpected item in WDQS response")
        seen.add(q)
        if "type" in row:
            t=row["type"]["value"].rsplit("/",1)[-1];result[q]["types"].add(t)
            if "root" in row:
                root=row["root"]["value"].rsplit("/",1)[-1]
                if root not in ROOTS:raise ValueError("Unexpected root")
                result[q]["matches"].add((t,root))
    if seen!=set(qids):raise ValueError("Incomplete WDQS result")
    return {q:{"types":sorted(v["types"]),"matches":[list(x) for x in sorted(v["matches"])],"state":"matched" if v["matches"] else "no-match" if v["types"] else "unknown-no-P31"} for q,v in result.items()}
def query_batch(qids):
    for i in range(3):
        try:return lookup(qids)
        except Exception as e:
            print("WIKIDATA_RETRY",json.dumps({"count":len(qids),"attempt":i+1,"error":str(e)[:200]}),flush=True)
            if i<2:time.sleep(min(60,5*2**i))
    return {q:{"types":[],"matches":[],"state":"unknown-query-failed"} for q in qids}
def levels(p,scored,type_base,bonus):
    score=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base),3)
    level=2 if score>=4.25 and not scored["gen"] else 1 if score>=2 else 0
    return score,level
def main():
    a=argparse.ArgumentParser()
    a.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));a.add_argument("--candidate",type=pathlib.Path,required=True);a.add_argument("--out",type=pathlib.Path,required=True)
    a.add_argument("--batch-size",type=int,default=80);a.add_argument("--pilot-only",action="store_true");a.add_argument("--cache",type=pathlib.Path)
    a=a.parse_args();assert 1<=a.batch_size<=100
    assert not a.out.resolve().is_relative_to(a.source.resolve())
    a.out.mkdir(parents=True,exist_ok=True)
    source,_,_,conflicts=load(a.source);assert not conflicts
    base=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text())
    candidate=json.loads((a.candidate/"rarity-candidate-reviewed-not-live.json").read_text())
    manifest=json.loads((a.candidate/"rarity-candidate-reviewed-manifest.json").read_text())
    assert digest(base)==BASE and set(candidate)==set(base) and digest(candidate)==manifest["candidateSha256"]
    assert len(candidate)==181741
    scored,type_base,bonus,_=historical_scores(source,base)
    # Exact QID, and any same-name entries in Paris, to expose duplicates.
    concorde=[]
    for k in sorted(candidate):
        p=source[k];n=p["n"].casefold()
        if p.get("wd")=="Q189503" or ("place de la concorde" in n and 48.80<=p["lat"]<=48.92 and 2.20<=p["lon"]<=2.45):
            concorde.append({"id":k,"name":p["n"],"qid":p.get("wd"),"category":p.get("c"),"subtype":p.get("t2"),"sl":p.get("sl",0),"mh":p.get("mh",0),"historicalScore":scored[k]["sc"],"historical":base[k],"candidate":candidate[k]})
    from rarete_territoriale_simulation import distance
    from rarete_aplusplus_comparison import FIXED
    grenoble_center=FIXED["Grenoble"][0]
    grenoble=[]
    for k in sorted(candidate):
        p=source[k]
        if candidate[k]!="exceptionnelle" or abs(p["lat"]-grenoble_center[0])>.13 or abs(p["lon"]-grenoble_center[1])>.21:continue
        d=distance(p,grenoble_center)
        if d<=12:grenoble.append({"id":k,"name":p["n"],"qid":p.get("wd"),"distanceKm":round(d,3),"score":scored[k]["sc"],"sl":p.get("sl",0),"candidate":candidate[k]})
    grenoble.sort(key=lambda r:r["distanceKm"])
    print("CIMES_GRENOBLE_EXCEPTIONALS",json.dumps(grenoble,ensure_ascii=False),flush=True)
    write(a.out/"grenoble-exceptionals.json",grenoble)
    write(a.out/"concorde.json",concorde)
    print("CIMES_CONCORDE",json.dumps(concorde,ensure_ascii=False),flush=True)
    # Cover all positive sitelink evidence, and separately summit QIDs which
    # may affect the additional remarkable floor even with zero sitelinks.
    relevant={k for k in candidate if (source[k].get("sl") or 0)>0 or summit(source[k])}
    by_q=collections.defaultdict(list);missing=[]
    for k in sorted(relevant):
        p=source[k];q=qid(p.get("wd"))
        if q:by_q[q].append(k)
        elif (p.get("sl") or 0)>0:missing.append(k)
    pilot=list(dict.fromkeys(["Q3149837","Q3323281","Q2873119","Q189503","Q5","Q178561"]+[r["qid"] for r in grenoble if qid(r["qid"])]))
    qids=sorted(set(by_q)|set(pilot),key=lambda q:int(q[1:]))
    print("CIMES_WIKIDATA_SCOPE",json.dumps({"placesWithQID":sum(map(len,by_q.values())),"uniqueQIDs":len(by_q),"positiveSitelinksWithoutQID":len(missing),"pilotOnly":a.pilot_only}),flush=True)
    cache={}
    if a.cache:
        data=json.loads(a.cache.read_text());assert data["roots"]==ROOTS
        cache={k:v for k,v in data["items"].items() if k in qids and v["state"] in ("matched","no-match","unknown-no-P31")}
    # Pilot first, so that connectivity and the known event can be audited
    # even if a later service outage makes the national scan incomplete.
    pending=[q for q in pilot if q not in cache]
    if pending:cache.update(query_batch(pending))
    print("CIMES_WIKIDATA_PILOT",json.dumps({q:cache[q] for q in pilot},ensure_ascii=False),flush=True)
    checkpoint=a.out/"wikidata-type-cache.json"
    def save():write(checkpoint,{"roots":ROOTS,"items":cache})
    save()
    if not a.pilot_only:
        pending=[q for q in qids if q not in cache]
        failures=0
        for i in range(0,len(pending),a.batch_size):
            batch=pending[i:i+a.batch_size];rows=query_batch(batch);cache.update(rows);save()
            failures=failures+1 if all(v["state"]=="unknown-query-failed" for v in rows.values()) else 0
            if i%(a.batch_size*10)==0:print("CIMES_WIKIDATA_PROGRESS",json.dumps({"checked":len(cache),"planned":len(qids)}),flush=True)
            if failures>=3:break
            time.sleep(1)
    affected=[];unknown=[];score_only=dict(candidate);strict_floor=dict(candidate)
    for q,ids in by_q.items():
        evidence=cache.get(q,{"state":"unknown-not-queried","types":[],"matches":[]})
        if evidence["state"].startswith("unknown"):
            unknown.extend({"id":k,"name":source[k]["n"],"qid":q,"state":evidence["state"]} for k in ids)
            continue
        if evidence["state"]!="matched":continue
        matched_types={t for t,r in evidence["matches"]}
        mixed=bool(set(evidence["types"])-matched_types)
        for k in ids:
            original=source[k];p=dict(original)
            if k in REVIEW_TYPES:p["c"],p["t2"]=REVIEW_TYPES[k]
            old_score,_=levels(p,scored[k],type_base,bonus)
            clean={**p,"sl":0}
            new_score,new_level=levels(clean,scored[k],type_base,bonus)
            # Purely score-based variant, preserving independently valid summit floor.
            cap=max(new_level,int(qualified_summit(clean)))
            # Separate sensitivity: a confirmed bad QID is also not evidence of
            # summit notability. Prominence remains independent.
            clean_floor={**clean,"wd":None,"wp":None,"wikipedia":None}
            cap_strict=max(new_level,int(qualified_summit(clean_floor)))
            old=L.index(candidate[k]);new=min(old,cap);strict=min(old,cap_strict)
            score_only[k]=L[new];strict_floor[k]=L[strict]
            affected.append({"id":k,"name":p["n"],"qid":q,"category":p.get("c"),"subtype":p.get("t2"),"sl":p.get("sl",0),"mh":p.get("mh",0),"types":evidence["types"],"roots":sorted({ROOTS[r] for t,r in evidence["matches"]}),"mixedP31Review":mixed,"scoreBefore":old_score,"scoreAfter":new_score,"candidateBefore":candidate[k],"scoreOnlyAfter":L[new],"strictSummitAfter":L[strict]})
    for r in grenoble:
        r["scoreOnlyAfter"]=score_only[r["id"]]
        r["strictSummitAfter"]=strict_floor[r["id"]]
        r["qidAuditState"]=cache.get(r["qid"],{"state":"unknown-not-queried"})["state"]
    write(a.out/"grenoble-exceptionals.json",grenoble)
    print("CIMES_GRENOBLE_AFTER",json.dumps(grenoble,ensure_ascii=False),flush=True)
    write(a.out/"wikidata-affected-places.json",affected)
    write(a.out/"wikidata-unknown-places.json",unknown)
    write(a.out/"wikidata-no-qid-positive-sitelinks.json",missing)
    changes=[r for r in affected if r["candidateBefore"]!=r["scoreOnlyAfter"]]
    report={"status":"audit-only-not-approved-not-live","candidateSha256":digest(candidate),"qidsPlanned":len(qids),"qidsResponded":sum(v["state"]!="unknown-query-failed" for v in cache.values()),"unknownQIDs":sum(cache.get(q,{"state":"unknown-not-queried"})["state"].startswith("unknown") for q in qids),"affectedPlaces":len(affected),"mixedTypePlaces":sum(r["mixedP31Review"] for r in affected),"scoreChanged":sum(r["scoreBefore"]!=r["scoreAfter"] for r in affected),"rarityChanged":len(changes),"changes":dict(collections.Counter(r["candidateBefore"]+"->"+r["scoreOnlyAfter"] for r in changes)),"candidateCounts":dict(collections.Counter(candidate.values())),"scoreOnlyCounts":dict(collections.Counter(score_only.values())),"strictSummitCounts":dict(collections.Counter(strict_floor.values())),"concorde":concorde,"grenoble":grenoble,"pilotOnly":a.pilot_only,"noQIDWithSitelinks":len(missing),"complete":not a.pilot_only and all(q in cache and not cache[q]["state"].startswith("unknown") for q in qids)}
    write(a.out/"report.json",report)
    for r in changes[:30]:print("CIMES_WIKIDATA_RARITY_CHANGE",json.dumps(r,ensure_ascii=False),flush=True)
    print("CIMES_WIKIDATA_REPORT",json.dumps(report,ensure_ascii=False),flush=True)
    # A partial audit is inspectable but never eligible as a final gate.
    if not a.pilot_only and not report["complete"]:raise SystemExit("National Wikidata audit incomplete; inspect checkpoint and unknowns before approval")
if __name__=="__main__":main()
