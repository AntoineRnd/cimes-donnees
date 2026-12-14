"""C+ sensitivity study: reuse qualified summit terrain, limit urban notoriety bias.
No catalogue, rarity registry, app or earned card writes.
"""
import argparse,collections,json,pathlib,re,math
from photo_priority_audit import load_registry,catalogue,canonicalize,rarity,has_photo,LEVELS,ATLAS
from photo_rarity_rebalance import evaluate,category,languages,qid,potential,CAMPS
from photo_reference_proposals import request,WIKIDATA,distance_m
from photo_national_batch import batches

NATURE={"sommet","cascade","lac","grotte","belvedere","reserve","dune","cap","col"}
CULTURE={"monument","eglise","chapelle","pont","phare","musee","tour","porte","abbaye","fort"}
GEN=re.compile(r"^(?:(?:le|la|les|un|une)\s+)?(?:(?:petit|petite|grand|grande|ancien|ancienne)\s+)?(?:sommet|pic|mont|col|belv[ée]d[èe]re|point de vue|rocher|cr[eê]te|aiguille|cascade|grotte|lac|réserve|fort|monument|musée|église|chapelle|tour|pont|phare|site)(?:\s+(?:du village|du bourg))?$",re.I)
CENTRES={**CAMPS,"Lyon":(45.764,4.8357),"Quimper":(47.9982,-4.0972),"Arcachon":(44.658,-1.168),"Voves":(48.2718,1.599)}
WITNESSES={"Tour Eiffel","Dune du Pilat","Fort de la Bastille","Chamechaude","Moucherotte","Dent de Crolles","Grand Ballon","Crêt de la Neige","Mont Saint-Michel","Château de Chambord","Pont du Gard","Château de Serviantin","Château de Terrebasse","Manoir du Dick"}
SCENARIOS=("baseline","C","Cplus_strict","Cplus_moderate")
def valid_name(p):
    n=(p.get("n") or "").strip()
    return bool(n and not p.get("unnamed") and not GEN.fullmatch(n))

def summit_proof(i,p,terrain,adjustments,aliases):
    # Skip aliased groups: coordinate changes need independent requalification.
    if category(p)!="sommet" or i in aliases:return None
    d=terrain.get(i,{})
    if d.get("status")!="ok":return None
    bonus=adjustments.get(i,d.get("dominance10Bonus",0))
    relief=d.get("relief",{}).get("2")
    if not isinstance(relief,(int,float)) or not isinstance(bonus,(int,float)):return None
    # Relative terrain evidence, not a measured topographic prominence.
    return {"bonus":bonus,"relief2km":relief}

def cplus(p,old,fr,proof,moderate):
    c=category(p);sl=languages(p)
    base=evaluate(p,old,fr)[3]
    if old==0 or not valid_name(p):return old,"unchanged"
    if old==2:
        # Keep C's castle selectivity; restore verified physical singularity
        # only for non-generic summits even without French article.
        if c=="sommet" and proof and proof["bonus"]>=1.5 and proof["relief2km"]>=250:
            return 2,"qualified_summit_relief"
        return base,"existing_exceptional_gate"
    if c=="sommet" and proof and proof["bonus"]>=1.5 and proof["relief2km"]>=(250 if moderate else 400):
        return 2,"qualified_summit_relief"
    if c in NATURE and fr is True and sl>=(3 if moderate else 5):
        return 2,"natural_notability"
    # Less automatic promotion for cultural urban features than C.
    if c in CULTURE and fr is True and sl>=(12 if moderate else 16):
        return 2,"cultural_notability"
    return old,"unchanged"

def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","previous","terrain","border"):
        a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--output",type=pathlib.Path,default=pathlib.Path("rarity-cplus"))
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    levels,aliases,overrides,m=load_registry(args.atlas_root)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Catalogue conflicts")
    prev=json.loads((args.previous/"summary.json").read_text())
    if prev["atlas_commit"]!=ATLAS or prev["api_failures"]:raise ValueError("Previous simulation mismatch")
    fr=json.loads((args.previous/"frwiki-evidence.json").read_text())
    terrain=json.loads((args.terrain/"dominance-cache.json").read_text())
    border_report=json.loads((args.border/"border/report.json").read_text())
    if not border_report["coverageCertified"] or border_report["coverageGaps"] or border_report["failedAdditionalQueries"]:raise ValueError("Border coverage not qualified")
    adjustments={r["id"]:r["newBonus"] for r in json.loads((args.border/"rarete-final/border-adjustments.json").read_text())}
    excluded_aliases=set(aliases)|set(aliases.values())
    rows=[];query=set()
    for i,p,ids,rs in canonicalize(raw,regions,aliases,overrides,True):
        old=LEVELS.index(rarity(i,p,levels));rows.append((i,p,old,rs))
        if old==1 and category(p) in NATURE and languages(p)>=3 and qid(p) and qid(p) not in fr:query.add(qid(p))
    if len(rows)!=185285:raise ValueError("Wrong pinned catalogue")
    failures=[]
    for part in batches(sorted(query),40):
        try:
            d=request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(part),"props":"sitelinks","sitefilter":"frwiki","format":"json"})
            for q in part:
                e=d.get("entities",{}).get(q)
                if e is not None and "missing" not in e:fr[q]=bool(e.get("sitelinks",{}).get("frwiki",{}).get("title"))
        except (OSError,ValueError,RuntimeError) as e:
            failures.append({"qids":part,"error":str(e)[:200]})
    results={s:{"levels":collections.defaultdict(collections.Counter),"categories":collections.Counter(),"camps":{k:collections.Counter() for k in CENTRES},"regions":collections.defaultdict(collections.Counter),"transitions":collections.Counter(),"reasons":collections.Counter(),"witnesses":[]} for s in SCENARIOS}
    changes=[]
    for i,p,old,rs in rows:
        f=fr.get(qid(p));proof=summit_proof(i,p,terrain,adjustments,excluded_aliases)
        x,y=cplus(p,old,f,proof,False),cplus(p,old,f,proof,True)
        values=((old,"unchanged"),(evaluate(p,old,f)[3],"C"),x,y)
        local=[k for k,(lat,lon) in CENTRES.items() if abs(p["lat"]-lat)<=.08 and abs(p["lon"]-lon)<=.15 and distance_m(lat,lon,p["lat"],p["lon"])<=8000]
        for s,(t,why) in zip(SCENARIOS,values):
            d=results[s];l=LEVELS[t];v=d["levels"][l];v["total"]+=1;v["photo_reference"]+=has_photo(p);v["description_field"]+=bool(p.get("desc"))
            if t==2:d["categories"][category(p)]+=1
            d["transitions"][LEVELS[old]+"->"+l]+=1
            if t>old:d["reasons"][why]+=1
            for k in local:d["camps"][k][l]+=1
            d["regions"][rs[0]][l]+=1
            if p.get("n") in WITNESSES:d["witnesses"].append({"id":i,"name":p["n"],"level":l,"reason":why})
        if any(t!=old for t,_ in values):
            changes.append({"id":i,"name":p.get("n"),"category":category(p),"regions":rs,"lat":p["lat"],"lon":p["lon"],"qid":qid(p),"sl":languages(p),"frwiki":f,"photo":has_photo(p),"terrain":proof,"scenarios":{s:{"rarity":LEVELS[t],"reason":why} for s,(t,why) in zip(SCENARIOS,values)}})
    for d in results.values():
        for v in d["levels"].values():
            v["missing_photo"]=v["total"]-v["photo_reference"]
            v["photo_pct"]=round(100*v["photo_reference"]/v["total"],2)
            v["share_pct"]=round(100*v["total"]/len(rows),2)
    if results["C"]["levels"]["exceptionnelle"]["total"]!=prev["scenarios"]["C_balanced"]["by_rarity"]["exceptionnelle"]["total"]:raise ValueError("C baseline did not reproduce")
    report={"atlas_commit":ATLAS,"catalogue_count":len(rows),"publication":False,"terrain_records":len(terrain),"border_adjustments":len(adjustments),"new_qids_requested":len(query),"api_failures":failures,"scenarios":results,
            "limitations":["No quotas or rarity changes based on photo presence","Terrain bonus relative to named catalogue peaks, not true topographic prominence or access certification","Only existing remarkable candidates eligible for promotion","No measured waterfall height or lake size used without verified data","Historical acquired rarities unchanged","Candidates must be reviewed before publication"]}
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (args.output/"changes-review.json").write_text(json.dumps(changes,ensure_ascii=False,separators=(",",":")))
    print("CPLUS_SIMULATION",json.dumps({s:{k:d[k] for k in ("levels","categories","camps","transitions","reasons")} for s,d in results.items()},ensure_ascii=False),flush=True)
    if failures:raise SystemExit(2)
if __name__=="__main__":main()
