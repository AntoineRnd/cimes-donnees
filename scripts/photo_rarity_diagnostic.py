"""Read-only rarity diagnosis before any additional change of national bases.
Reproduce the exact historical scorer; use corrected two-lever candidate.
Exclude cebwiki and warwiki in a bounded, evidence-backed sensitivity analysis.
Never publish or change the candidate map; protect castles and summit tiers.
"""
import argparse,collections,json,math,pathlib,re,sys,time
from photo_priority_audit import load_registry,catalogue,canonicalize,digest,has_photo,ATLAS
from photo_reference_proposals import request,WIKIDATA
from photo_national_batch import batches
from photo_rarity_minimal import heritage
from photo_rarity_two_levers import natural_increment,MINIMAL,norm
CANDIDATE="031ccd7ccd4f262d77037cc06816fe0124ec2ae49edab882912171fd5a59c7c8"
WITNESSES={"a4781067":"Lac d'Annecy","a148891":"Lac du Bourget","w298347560":"Gouffre de Padirac","n5541498001":"Col du Galibier","n1690285339":"Pointe du Raz","n1325415159":"Cascade de Sillans","a109334912":"Opéra Garnier","n497205934":"Saut du Doubs","n9027126157":"Cap Blanc-Nez"}
EXCLUDED={"cebwiki","warwiki"}
# Wikipedia project site IDs only, not Commons, Wikidata, Wikivoyage, Wikisource etc.
NOT_WIKIPEDIA={"commonswiki","wikidatawiki","specieswiki","mediawikiwiki","metawiki","incubatorwiki","testwiki","test2wiki","testwikidatawiki","foundationwiki","outreachwiki","strategywiki","wikimaniawiki","nostalgiawiki","sourceswiki","advisorywiki","officewiki"}
def wiki_sites(entity):
    sl=entity.get("sitelinks")
    if not isinstance(sl,dict) or "missing" in entity:return None
    return {k for k in sl if re.fullmatch(r"[a-z][a-z0-9_]*wiki",k) and k not in NOT_WIKIPEDIA and not k.startswith(("test","wikimania"))}
def historic_mh(p):
    return 1.5 if p.get("mh")==2 else .75 if p.get("mh")==1 else .5 if p.get("mho") else 0
def wiki_bonus(n):return min(3,.5*math.log2(1+max(0,int(n or 0))))
def group(p):
    c=p.get("c") or "unknown";s=p.get("t2")
    return c+("/"+s if s else "")
def castle(p):return p.get("c")=="chateau" or p.get("t2") in ("chateau","manoir","hotel_particulier")
def stored_filtered(n,sites):
    # This sensitivity keeps the historical catalogue count as its denominator;
    # current actual Wikipedia counts are reported separately to expose drift.
    if sites is None:return None
    return max(0,int(n or 0)-len(EXCLUDED&sites))
def band(s):return 3.75<=s<4.25
def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","qualified-scripts","minimal","direct","candidate","output"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--prior",type=pathlib.Path)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(args.qualified_scripts.resolve()))
    from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,REVIEW_TYPES,FIXED
    from rarete_atlas_staging import load,digest as original_digest
    from rarete_territoriale_simulation import summit,GEN_ALL
    from photo_reference_proposals import distance_m
    levels,aliases,overrides,_=load_registry(args.atlas_root)
    mini=json.loads((args.minimal/"candidate-not-live.json").read_text())
    current=json.loads((args.candidate/"candidate-not-live.json").read_text())
    prev=json.loads((args.candidate/"summary.json").read_text())
    if digest(mini)!=MINIMAL or digest(current)!=CANDIDATE or set(mini)!=set(current) or set(current)!=set(levels):raise ValueError("Wrong pinned registry or candidate")
    if prev["candidate_digest"]!=CANDIDATE or prev["api_failures"]:raise ValueError("Wrong corrected report")
    if args.prior:
        saved=json.loads((args.prior/"summary.json").read_text())
        rows=json.loads((args.prior/"rows.json").read_text())
        if saved["candidate_digest"]!=CANDIDATE or saved["scope_rows"]!=len(rows) or len({r["id"] for r in rows})!=len(rows):
            raise ValueError("Invalid diagnostic checkpoint")
        if any(current.get(r["id"])!=r["current_rarity"] for r in rows):
            raise ValueError("Checkpoint tier mismatch")
        byid={r["id"]:r for r in rows}
        qids={r["qid"] for r in rows if re.fullmatch(r"Q\d+",str(r["qid"] or ""))}
        print("RARITY_CHECKPOINT",len(rows),len(qids),flush=True)
    else:
        reject={r["id"] for r in json.loads((args.direct/"rejected.json").read_text())}
        if len(reject)!=91:raise ValueError("Wrong identity corrections")
        source,_,_,conflicts=load(args.atlas_root/"enrichi")
        if conflicts:raise ValueError("Conflicting historical catalogue")
        base=json.loads((args.atlas_root/"enrichi/rarete/rarete-par-lieu-corrigee.json").read_text())
        if original_digest(base)!=BASE:raise ValueError("Wrong historic scorer input")
        scored,type_base,bonus,_=historical_scores(source,base)
        raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
        if conflicts:raise ValueError("Conflicting canonical catalogue")
        areas=prev["lake_area_evidence"]["area_by_qid"]
        rows=[];qids=set();byid={}
        for i,p,ids,rs in canonicalize(raw,regions,aliases,overrides,True):
            if i not in current:continue
            v=dict(p)
            if i in REVIEW_TYPES:v["c"],v["t2"]=REVIEW_TYPES[i]
            if i in reject:v.update(sl=0,wd=None,wp=None,wikipedia=None)
            if v.get("c")=="lac" and not float(v.get("ha") or 0) and areas.get(v.get("wd")) is not None:v["ha"]=areas[v["wd"]]
            is_summit=summit(v) or i in overrides
            is_castle=castle(v)
            generic=bool(p.get("unnamed") or not (v.get("n") or "").strip() or scored.get(i,{}).get("gen",False) or GEN_ALL.fullmatch((v.get("n") or "").strip()))
            b=type_base(v);mh=historic_mh(v);sl=int(v.get("sl") or 0)
            mem=memorial_bonus(v,type_base);nature,nature_kind=natural_increment(v)
            # The previous simulation held existing exceptionals and protected
            # classes unchanged; their score components here are diagnostic only.
            score=round(b+mh+mem+wiki_bonus(sl)+nature,3)
            if abs(b+bonus(v)+mem-(b+mh+mem+min(2,wiki_bonus(sl))))>1e-8:raise ValueError("Unexpected historical bonus formula")
            near_paris=distance_m(*FIXED["Paris"][0],p["lat"],p["lon"])<=8000
            r={"id":i,"name":p.get("n"),"category":v.get("c"),"subtype":v.get("t2"),"family":v.get("f") or "unknown","category_detail":group(v),"qid":v.get("wd"),"base":b,"mh_bonus":mh,"memorial_bonus":mem,"languages_stored":sl,"wiki_bonus_raw":round(wiki_bonus(sl),3),"nature_bonus":nature,"nature_rule":nature_kind,"total_raw":score,"current_rarity":current[i],"minimal_rarity":mini[i],"castle_protected":is_castle,"summit_protected":is_summit,"generic":generic,"heritage_gate":heritage(v,is_summit),"photo":has_photo(p),"paris_8km":near_paris}
            # Only rows scoring >=3.75 can enter the near-threshold band after
            # subtracting language counts. Include all nine witnesses independently.
            if (score>=3.75 and not is_castle and not generic) or i in WITNESSES:
                rows.append(r);byid[i]=r
                if re.fullmatch(r"Q\d+",str(r["qid"] or "")):qids.add(r["qid"])
    if not set(WITNESSES)<=set(byid):raise ValueError("Missing canonical witness")
    evidence={};failures=[]
    if args.prior:
        saved_evidence=json.loads((args.prior/"sitelink-evidence.json").read_text())
        evidence={q:v for q,v in saved_evidence.items() if q in qids and isinstance(v,list)}
    initial_resolved=len(evidence)
    prioritized=list(dict.fromkeys(byid[i]["qid"] for i in ("n1325415159","n497205934","n5541498001",*WITNESSES) if byid[i]["qid"] in qids and byid[i]["qid"] not in evidence))
    remaining=sorted(qids-set(evidence)-set(prioritized))
    work=([prioritized] if prioritized else [])+list(batches(remaining,40))
    paused=False;consecutive_failures=0
    for part in work:
        for attempt in range(2):
            try:
                d=request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(part),"props":"sitelinks","format":"json","maxlag":5})
                for q in part:
                    sites=wiki_sites(d.get("entities",{}).get(q,{}))
                    if sites is not None:evidence[q]=sorted(sites)
                consecutive_failures=0
                break
            except (OSError,ValueError,RuntimeError) as e:
                msg=str(e)[:250]
                temporary=any(x in msg.lower() for x in ("maxlag","429","503","too busy","timeout","timed out"))
                if temporary and attempt==0:
                    print("WIKIDATA_BACKOFF",msg,flush=True)
                    time.sleep(60)
                    continue
                failures.append({"qids":part,"error":msg})
                consecutive_failures+=1
                if temporary or consecutive_failures>=2:paused=True
                break
        (args.output/"sitelink-evidence.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2))
        print("WIKIDATA_PROGRESS",len(evidence),"/",len(qids),flush=True)
        if paused:break
        time.sleep(2)
    unresolved=sorted(qids-set(evidence))
    if unresolved and not failures:failures.append({"qids":unresolved,"error":"Unresolved Wikidata entities; no inferred language count"})
    (args.output/"pending-qids.json").write_text(json.dumps(unresolved,indent=2))
    families=collections.defaultdict(collections.Counter)
    details=collections.defaultdict(collections.Counter)
    examples=collections.defaultdict(list);adjusted_unknown=0;drift=0;affected=0
    promotions=collections.defaultdict(collections.Counter)
    for r in rows:
        sites=set(evidence[r["qid"]]) if r["qid"] in evidence else None
        sl=r["languages_stored"]
        filtered=stored_filtered(sl,sites) if sites is not None else (0 if sl==0 else None)
        r.update({"excluded_editions":sorted(EXCLUDED&sites) if sites is not None else None,"languages_filtered_historical":filtered,"languages_live_wikipedia":len(sites) if sites is not None else None,"languages_live_filtered":len(sites-EXCLUDED) if sites is not None else None,"frwiki":("frwiki" in sites) if sites is not None else None})
        if sites is not None:
            drift+=len(sites)!=sl;affected+=bool(EXCLUDED&sites)
        r["wiki_bonus_filtered"]=round(wiki_bonus(filtered),3) if filtered is not None else None
        # Re-evaluate the independent memorial gate if languages fall below 3.
        mem=r["memorial_bonus"] if filtered is None or filtered>=3 else 0
        r["memorial_bonus_filtered"]=mem if filtered is not None else None
        r["total_filtered"]=round(r["base"]+r["mh_bonus"]+mem+wiki_bonus(filtered)+r["nature_bonus"],3) if filtered is not None else None
        r["delta_to_4_25"]=round(max(0,4.25-r["total_filtered"]),3) if filtered is not None else None
        if r["castle_protected"] or r["generic"]:continue
        if r["current_rarity"]=="exceptionnelle":
            for k,table in ((r["family"],families),(r["category_detail"],details)):
                table[k]["current_exceptional_in_scope"]+=1
                if r["total_filtered"] is not None and r["total_filtered"]<4.25:table[k]["exceptional_below_threshold_diagnostic_only"]+=1
            continue
        if r["total_filtered"] is None:adjusted_unknown+=1
        for k,table in ((r["family"],families),(r["category_detail"],details)):
            c=table[k]
            if band(r["total_raw"]):
                c["raw_near_all"]+=1
                if r["summit_protected"]:c["raw_near_protected_summit"]+=1
                else:c["raw_near_mutable"]+=1
            if r["total_filtered"] is None:c["filter_unknown"]+=1
            elif band(r["total_filtered"]):
                c["filtered_near_all"]+=1
                if r["summit_protected"]:c["filtered_near_protected_summit"]+=1
                else:
                    c["filtered_near_mutable"]+=1
                    if not r["heritage_gate"] or r["frwiki"] is True:
                        c["filtered_near_gate_pass"]+=1
                        c["filtered_near_gate_pass_photo"]+=r["photo"]
                    else:c["filtered_near_heritage_blocked_or_unknown"]+=1
            elif r["total_filtered"]>=4.25:c["already_above_threshold_but_not_exceptional"]+=1
        if r["summit_protected"] or r["total_filtered"] is None:continue
        if r["heritage_gate"] and r["frwiki"] is not True:continue
        if r["total_filtered"]>=4.25:continue
        for increment in (.25,.5,.75,1):
            if r["total_filtered"]+increment>=4.25:
                k=str(increment);z=promotions[r["category_detail"]]
                z[k]+=1;z[k+"_photo"]+=r["photo"];z[k+"_paris"]+=r["paris_8km"]
        if band(r["total_filtered"]):examples[r["category_detail"]].append(r)
    witness={label:byid[i] for i,label in WITNESSES.items()}
    for label,r in witness.items():
        # Verify components against the prior simulation, not merely a name.
        old=next(x for x in prev["witnesses"][label] if x["id"]==r["id"])
        if abs(old["new_score"]-r["total_raw"])>.0011:raise ValueError("Witness score mismatch: "+label)
    report={"atlas_commit":ATLAS,"candidate_digest":CANDIDATE,"named_cards":len(current),"current_counts":dict(collections.Counter(current.values())),"threshold":4.25,"band":"[3.75,4.25)","scope_rows":len(rows),"qids_requested":len(qids),"qids_resolved":len(evidence),"prior_resolved":initial_resolved,"qids_pending":len(unresolved),"endpoint_paused":paused,"diagnostic_complete":not unresolved and not failures,"api_failures":failures,"language_excluded":sorted(EXCLUDED),"entities_or_rows_with_excluded_editions":affected,"rows_with_stored_vs_live_count_drift":drift,"nonexceptional_filter_unknown":adjusted_unknown,"witnesses":witness,"by_family":families,"by_category_detail":details,"increment_sensitivity_on_rows_already_at_least_3_75":promotions,"publication":False,"limitations":["No candidate map was changed; no new family bonus applied.","Raw band excludes generic/unnamed and castles; protected summits reported separately.","The language filter subtracts currently observed cebwiki/warwiki from the stored historical count. Exact historical language lists were not preserved; live all-Wikipedia counts and drift are reported separately.","Unknown QIDs with nonzero stored languages remain unresolved. No guess or fabricated zero.","Sensitivity for +0.75/+1 is restricted to the >=3.75 raw scope and is therefore a lower bound, not a full scenario.","Photo reference presence does not establish image identity or legal rights.","Current exceptionals, including summits, are not demoted by this report."]}
    for name,value in (("summary",report),("rows",rows),("sitelink-evidence",evidence),("near-examples",{k:sorted(v,key=lambda x:(-x["total_filtered"],x["id"]))[:12] for k,v in examples.items()})):
        (args.output/(name+".json")).write_text(json.dumps(value,ensure_ascii=False,indent=2))
    print("RARITY_DIAGNOSTIC",json.dumps(report,ensure_ascii=False),flush=True)
    if failures or unresolved:raise SystemExit(2)
if __name__=="__main__":main()
