"""Minimal rarity correction on the qualified V1 consolidated registry.
Keep every qualified summit and all unrelated assignments unchanged.
Only castle base 3 -> 2 and a verified missing French article heritage gate.
Never deploy, never migrate earned cards.
"""
import argparse,collections,json,pathlib,sys
from photo_priority_audit import load_registry,catalogue,canonicalize,rarity,has_photo,LEVELS,ATLAS,digest
from photo_reference_proposals import distance_m

PATRIMONY={"chateau","fort","ruines","tour","porte","monument","eglise","chapelle","abbaye","pont","moulin","site","parc","jardin","musee","manoir","hotel_particulier","phare","temple","synagogue","mosquee","calvaire","oratoire","lavoir","fontaine","memorial"}
SUBTYPES={"chateau","manoir","hotel_particulier","musee","phare","culte","memorial","sculpture"}
WITNESSES={"Chamechaude":"n433265195","Moucherotte":"n1508804918","Dent de Crolles":"n26862779","Grand Ballon":"n26862526"}
def heritage(p,is_summit):
    return not is_summit and p.get("t2") not in ("dune","cap") and (p.get("c") in PATRIMONY or p.get("t2") in SUBTYPES)
def corrected(old,p,is_summit,fr,old_base,score,generic):
    if old!=2 or is_summit:return old,[]
    reasons=[]
    if (p.get("c")=="chateau" or p.get("t2")=="chateau") and old_base==3 and p.get("t2") not in ("dune","cap"):
        if round(score-1,3)<4.25 or generic:reasons.append("castle_base_3_to_2")
    if heritage(p,is_summit) and fr is False:reasons.append("heritage_no_frwiki")
    return (1 if reasons else old),reasons

def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","qualified-scripts","qualified","direct","previous"):
        a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--output",type=pathlib.Path,default=pathlib.Path("rarity-minimal"))
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(args.qualified_scripts.resolve()))
    from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,REVIEW_TYPES,FIXED
    from rarete_atlas_staging import load,digest as original_digest
    from rarete_territoriale_simulation import summit
    levels,aliases,overrides,m=load_registry(args.atlas_root)
    # Check that the exact consolidated registry is the one qualified yesterday.
    qpath=args.qualified/"consolidated/rarity-consolidated-not-live.json"
    qualified=json.loads(qpath.read_text())
    if qualified!={i:LEVELS[v] for i,v in levels.items()}:raise ValueError("Qualified V1 registry differs from pinned delivery")
    direct=json.loads((args.direct/"report.json").read_text())
    rejected={r["id"] for r in json.loads((args.direct/"rejected.json").read_text())}
    if direct["differencesFromReviewed74"]!=0 or len(rejected)!=91 or direct["nationalCandidateSha256"]!="4fa61b47972c6ed5e76a1e78094d1e952cfd477f29ffeef91161b53f5f8dc15e":raise ValueError("Wrong direct identity correction")
    prev=json.loads((args.previous/"summary.json").read_text())
    if prev["atlas_commit"]!=ATLAS or prev["api_failures"] or prev["verified_qids"]!=prev["requested_qids"]:raise ValueError("Invalid French sitelink evidence")
    fr=json.loads((args.previous/"frwiki-evidence.json").read_text())
    source,_,_,conflicts=load(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Source conflicts")
    base=json.loads((args.atlas_root/"enrichi/rarete/rarete-par-lieu-corrigee.json").read_text())
    if original_digest(base)!=BASE or len(base)!=181741:raise ValueError("Historical score source mismatch")
    scored,type_base,bonus,_=historical_scores(source,base)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Catalogue conflicts")
    rows=[];changes=[];unknown=[];final={}
    for i,p,ids,rs in canonicalize(raw,regions,aliases,overrides,True):
        old=LEVELS.index(rarity(i,p,levels))
        if i not in levels:
            if old!=0:raise ValueError("Unexpected unregistered tier")
            rows.append((i,p,old,old));continue
        v=dict(p)
        if i in REVIEW_TYPES:v["c"],v["t2"]=REVIEW_TYPES[i]
        if i in rejected:v.update(sl=0,wd=None,wp=None,wikipedia=None)
        is_summit=summit(v) or i in overrides
        f=fr.get(v.get("wd"))
        if old==2 and heritage(v,is_summit) and f is None:unknown.append({"id":i,"name":v.get("n"),"qid":v.get("wd")})
        b=type_base(v)
        score=round(b+bonus(v)+memorial_bonus(v,type_base),3)
        new,why=corrected(old,v,is_summit,f,b,score,scored[i]["gen"])
        if is_summit and new!=old:raise ValueError("Qualified summit changed")
        final[i]=LEVELS[new]
        rows.append((i,p,old,new))
        if new!=old:changes.append({"id":i,"name":p["n"],"category":v.get("c"),"subtype":v.get("t2"),"qid":v.get("wd"),"frwiki":f,"old_score":score,"new_score":round(score-1,3) if (v.get("c")=="chateau" or v.get("t2")=="chateau") and b==3 else score,"photo":has_photo(p),"reasons":why})
    if len(rows)!=185285 or len(final)!=181727 or set(final)!=set(qualified):raise ValueError("Catalogue denominator mismatch")
    counts=collections.Counter(final.values());old_counts=collections.Counter(qualified.values())
    def metrics(which):
        by=collections.defaultdict(collections.Counter);categories=collections.Counter();local=collections.defaultdict(collections.Counter)
        for i,p,old,new in rows:
            v=(old,new)[which];k=LEVELS[v];by[k]["total"]+=1;by[k]["photo_reference"]+=has_photo(p)
            if v==2:categories[p.get("c") or "unknown"]+=1
            for city,(xy,_,_) in FIXED.items():
                if distance_m(*xy,p["lat"],p["lon"])<=8000:local[city][k]+=1
            if distance_m(44.702,6.868,p["lat"],p["lon"])<=12000:local["Saint-Veran_12km"][k]+=1
        for v in by.values():v["photo_pct"]=round(100*v["photo_reference"]/v["total"],2)
        return {"all_places":by,"exceptional_categories":categories,"local":local}
    before,after=metrics(0),metrics(1)
    pct=100*counts["exceptionnelle"]/len(final)
    castle_pct=100*after["exceptional_categories"]["chateau"]/counts["exceptionnelle"] if counts["exceptionnelle"] else 0
    witnesses={n:final[i] for n,i in WITNESSES.items()}
    gates={"castle_share_under_30":castle_pct<30,"paris_no_increase":after["local"]["Paris"]["exceptionnelle"]<=before["local"]["Paris"]["exceptionnelle"],
           "witnesses_preserved":all(v=="exceptionnelle" for v in witnesses.values()),"named_exceptional_1_5_to_3_pct":1.5<=pct<=3,"no_unresolved_exceptional_heritage_frwiki":not unknown}
    report={"atlas_commit":ATLAS,"qualified_registry_digest":digest(qualified),"candidate_registry_digest":digest(final),
            "denominators":{"raw_catalogue":len(raw),"named_before_aliases":len(base),"named_after_aliases":len(final),"all_after_aliases":len(rows),"unnamed":len(rows)-len(final)},
            "named_counts_before":old_counts,"named_counts_after":counts,"named_exceptional_pct":round(pct,4),"all_exceptional_pct":round(100*counts["exceptionnelle"]/len(rows),4),"castle_share_pct":round(castle_pct,4),
            "before":before,"after":after,"changes":len(changes),"change_reasons":collections.Counter(r for x in changes for r in x["reasons"]),
            "witnesses":witnesses,"unresolved_heritage_frwiki":unknown,"gates":gates,"candidate_qualified":all(gates.values()),"publication":False,
            "note":"No new promotions or territorial rule. Existing qualified summit mapping is preserved exactly, including border corrections and aliases. The 1.5–3% range is checked on named cards; no forced quota. Unknown evidence is held for review."}
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (args.output/"changes-review.json").write_text(json.dumps(changes,ensure_ascii=False,separators=(",",":")))
    (args.output/"candidate-not-live.json").write_text(json.dumps(final,ensure_ascii=False,separators=(",",":")))
    print("MINIMAL_RARITY",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
