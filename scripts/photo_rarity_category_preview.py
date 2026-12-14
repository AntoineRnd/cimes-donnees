"""National minimum by category, review-only. No publishing or app changes.
Use the pinned 2089-exceptional candidate; preserve all its assignments.
Wikidata is unavailable: unresolved historical language counts use a
conservative lower bound, NOT a verified exclusion. Freeze nothing yet.
"""
import argparse,collections,csv,hashlib,json,math,pathlib,random,re,sys,zipfile
from photo_priority_audit import load_registry,catalogue,canonicalize,digest,has_photo,ATLAS,LEVELS
from photo_rarity_diagnostic import CANDIDATE,WITNESSES,wiki_bonus,historic_mh,EXCLUDED
from photo_rarity_two_levers import natural_increment,MINIMAL
from photo_rarity_minimal import heritage
from photo_reference_proposals import distance_m

CAP={"lavoir","calvaire","croix","fontaine","oratoire","petit_patrimoine"}
# Explicit review list from the 40 observed catalogue categories. Small heritage
# and unknown/new categories receive no percentile-based exceptional fill.
ELIGIBLE={"arbre","art_urbain","belvedere","cap","cascade","chapelle","chateau","col","colline","curiosite","dune","eglise","fort","grotte","lac","memorial","monument","mosquee","moulin","musee","parc","phare","plage","pont","port","porte","reserve","ruines","sculpture","site","synagogue","temple","tour","manoir","hotel_particulier"}
MIN_CATEGORY=40
MIN_EXCEPTIONAL_PERCENTILE_SCORE=3.0
MIN_REMARKABLE_PERCENTILE_SCORE=1.0
T2={"phare","dune","cap","plage","port","musee","hotel_particulier","manoir","chateau","sculpture","art_urbain","place","memorial"}
CENTERS_EXTRA={"Biviers":(45.237,5.808),"La Morte":(45.029,5.861),"Saint-Véran":(44.702,6.868)}
def category(p):
    c=p.get("c") or "unknown";t=p.get("t2")
    if c in CAP:return c
    if c=="chateau" or t=="chateau":return "chateau"
    if t in T2 and not(t=="memorial" and c not in ("monument","curiosite","site")):return t
    return c

def languages(stored,sites,exact=False):
    n=max(0,int(stored or 0))
    if sites is None:return max(0,n-2),n,"unverified_lower_bound" if n else "zero_stored"
    if exact:
        count=len(set(sites)-EXCLUDED)
        return count,count,"snapshot_verified"
    return max(0,n-len(set(sites)&EXCLUDED)),n,"observed_exclusion"

def rank(r):
    return (r["score"],r["languages_used"],int(r["photo"]))
def stable(r):
    return hashlib.sha256(("cimes-category-v1:"+r["id"]).encode()).hexdigest()
def ordered(rows):
    return sorted(rows,key=lambda r:(-r["score"],-r["languages_used"],-int(r["photo"]),stable(r)))

def quota(n,pct):
    # integer arithmetic, ceil; a minimum not a cap
    return (n*pct+999)//1000

def fill(rows,current,target,tier,eligible,whole_score_groups=False):
    already=sum(current[r["id"]]==tier for r in rows)
    need=max(0,target-already)
    pool=ordered([r for r in rows if LEVELS.index(current[r["id"]])<LEVELS.index(tier) and eligible(r)])
    chosen=pool[:need]
    boundary=None;decision="no_boundary";rejected_group=0;overshoot=0
    if whole_score_groups and chosen and len(pool)>len(chosen):
        boundary=chosen[-1]["score"]
        above=[r for r in pool if r["score"]>boundary]
        equal=[r for r in pool if r["score"]==boundary]
        if len(above)+len(equal)>need:
            overshoot=already+len(above)+len(equal)-target
            # Strictly less than 20% of category target; all or none.
            if overshoot*5<target:
                chosen=above+equal;decision="include_whole_group"
            else:
                chosen=above;decision="stop_before_group";rejected_group=len(equal)
        else:decision="complete_group"
    for r in chosen:current[r["id"]]=tier
    cutoff=rank(chosen[-1]) if chosen else None
    tied=sum(rank(r)==cutoff for r in pool) if cutoff is not None else 0
    tied_selected=sum(rank(r)==cutoff for r in chosen) if cutoff is not None else 0
    return chosen,{"requested":target,"needed":need,"added":len(chosen),"shortfall":max(0,need-len(chosen)),"cutoff_score":cutoff[0] if cutoff else None,"cutoff_languages":cutoff[1] if cutoff else None,"cutoff_photo":bool(cutoff[2]) if cutoff else None,"exact_tie_pool":tied,"exact_tie_selected":tied_selected,"extra_if_inclusive_tuple":tied-tied_selected,"extra_if_inclusive_score":sum(r["score"]>=cutoff[0] for r in pool)-len(chosen) if cutoff else 0,"boundary_score":boundary,"boundary_decision":decision,"rejected_score_group":rejected_group,"potential_overshoot":overshoot,"whole_score_groups":whole_score_groups}

def exceptional_eligible(r):
    return not (r["generic"] or r["protected_summit"] or r["category"] in CAP or r["heritage_gate"] and r["frwiki"] is False)

def excluded_place(r):
    # Also catch squares and named courses classified as parks or sites.
    return r["category"] in ("place","square","cours") or bool(re.match(r"^(?:(?:le|la|les)\s+)?(?:square|cours|place)\b",(r.get("name") or "").strip(),re.I))

def exceptional_percentile_eligible(r):
    return exceptional_eligible(r) and not excluded_place(r) and r["score"]>=MIN_EXCEPTIONAL_PERCENTILE_SCORE

def remarkable_eligible(r):
    return not r["protected_summit"] and not r["unnamed"] and r["score"]>=MIN_REMARKABLE_PERCENTILE_SCORE

def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","qualified-scripts","minimal","direct","candidate","previous","diagnostic","output"):
        a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--snapshot",type=pathlib.Path)
    a.add_argument("--approved-preview",type=pathlib.Path)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    if bool(args.snapshot)!=bool(args.approved_preview):raise ValueError("Snapshot and approved preview must be provided together")
    sys.path.insert(0,str(args.qualified_scripts.resolve()))
    from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,REVIEW_TYPES,FIXED
    from rarete_atlas_staging import load,digest as original_digest
    from rarete_territoriale_simulation import summit,GEN_ALL,CENTRES
    def read(p):return json.loads(p.read_text())
    levels,aliases,overrides,_=load_registry(args.atlas_root)
    mini=read(args.minimal/"candidate-not-live.json")
    before=read(args.candidate/"candidate-not-live.json")
    prev=read(args.candidate/"summary.json")
    diag=read(args.diagnostic/"summary.json")
    if digest(mini)!=MINIMAL or digest(before)!=CANDIDATE or set(before)!=set(levels):raise ValueError("Wrong pinned candidate")
    if prev["candidate_digest"]!=CANDIDATE or diag["candidate_digest"]!=CANDIDATE:raise ValueError("Wrong reports")
    if prev["api_failures"]:raise ValueError("Unqualified starting candidate")
    evidence=read(args.diagnostic/"sitelink-evidence.json")
    snapshot=None;approved=None
    if args.snapshot:
        snapshot=read(args.snapshot/"summary.json")
        approved=read(args.approved_preview/"candidate-not-live.json")
        expected="0a851fd4510d82c1e8efea61bf031d9a1d97df5abfde7f16dfa7331f18a532d8"
        if snapshot["preview_digest"]!=expected or digest(approved)!=expected or set(approved)!=set(before):raise ValueError("Wrong approved preview")
        if snapshot["source_type"]!="official_wikimedia_sql_snapshot" or snapshot["source_date"]!="20261201" or snapshot["source_sha256"]!="c1a9784398b5cb85ea978ebf6134669e606bc43cfa8e8a03a38fa0cc9b492a12":raise ValueError("Wrong official snapshot")
        evidence=read(args.snapshot/"sitelink-evidence.json")
        if len(evidence)!=snapshot["resolved_catalogue_qids"]:raise ValueError("Incomplete snapshot evidence")
    fr=read(args.previous/"frwiki-evidence.json")
    reject={r["id"] for r in read(args.direct/"rejected.json")}
    if len(reject)!=91:raise ValueError("Wrong identity corrections")
    source,_,_,conflicts=load(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Historical source conflicts")
    base=read(args.atlas_root/"enrichi/rarete/rarete-par-lieu-corrigee.json")
    if original_digest(base)!=BASE:raise ValueError("Wrong historic score source")
    scored,type_base,_,_=historical_scores(source,base)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Canonical source conflicts")
    areas=prev["lake_area_evidence"]["area_by_qid"]
    groups=collections.defaultdict(list);rows=[];allrows=[]
    for i,p,ids,rs in canonicalize(raw,regions,aliases,overrides,True):
        v=dict(p)
        if i in REVIEW_TYPES:v["c"],v["t2"]=REVIEW_TYPES[i]
        if i in reject:v.update(sl=0,wd=None,wp=None,wikipedia=None)
        if v.get("c")=="lac" and not float(v.get("ha") or 0) and areas.get(v.get("wd")) is not None:v["ha"]=areas[v["wd"]]
        cat=category(v);protected=summit(v) or i in overrides
        generic=bool(p.get("unnamed") or not (v.get("n") or "").strip() or scored.get(i,{}).get("gen",False) or GEN_ALL.fullmatch((v.get("n") or "").strip()))
        b=type_base(v)
        if cat=="chateau" and b==3:b=2
        n,upper,status=languages(v.get("sl"),evidence.get(v.get("wd")),exact=bool(snapshot))
        mh=historic_mh(v);mem=memorial_bonus({**v,"sl":n},type_base)
        nature,_=natural_increment(v)
        if cat=="col" and not protected:nature+=.5
        score=round(b+mh+mem+wiki_bonus(n)+nature,3)
        score_upper=round(b+mh+memorial_bonus({**v,"sl":upper},type_base)+wiki_bonus(upper)+nature,3)
        sites=evidence.get(v.get("wd"));f=("frwiki" in sites) if sites is not None else fr.get(v.get("wd"))
        r={"id":i,"name":p.get("n"),"lat":p["lat"],"lon":p["lon"],"category":cat,"raw_category":v.get("c"),"subtype":v.get("t2"),"family":v.get("f"),"qid":v.get("wd"),"base":b,"mh_bonus":mh,"nature_bonus":nature,"languages_used":n,"languages_stored":max(0,int(v.get("sl") or 0)),"language_status":status,"score":score,"score_upper":score_upper,"photo":has_photo(p),"frwiki":f,"heritage_gate":heritage(v,protected),"generic":generic,"unnamed":i not in before,"protected_summit":protected,"regions":rs,"old":before.get(i,"classique")}
        allrows.append(r)
        if i in before:groups[cat].append(r);rows.append(r)
    if len(rows)!=181727 or len(allrows)!=185285 or len({r["id"] for r in allrows})!=185285:raise ValueError("Unexpected catalogue")
    final=dict(before);details={};panels={};changes=[];cap_conflicts=[]
    percentile_promoted=set();remarkable_promoted=set()
    for cat,group in sorted(groups.items()):
        n=len(group)
        oldcounts=collections.Counter(before[r["id"]] for r in group)
        # Keep the qualified mountain method; do not rank peaks using
        # an incomplete reconstruction without their isolation evidence.
        frozen=cat=="sommet" or all(r["protected_summit"] for r in group)
        cap_conflicts.extend(r["id"] for r in group if cat in CAP and r["old"]=="exceptionnelle")
        national=[]
        if not frozen and cat not in CAP:
            for r in group:
                if final[r["id"]]!="exceptionnelle" and exceptional_eligible(r) and r["score"]>=4.25:
                    final[r["id"]]="exceptionnelle";national.append(r)
        percentile_eligible=cat in ELIGIBLE and n>=MIN_CATEGORY and not frozen and cat not in CAP
        exc_target=quota(n,25) if percentile_eligible else 0
        if not percentile_eligible:
            exc_added=[];exc={"requested":exc_target,"needed":max(0,exc_target-oldcounts["exceptionnelle"]),"added":0,"shortfall":max(0,exc_target-oldcounts["exceptionnelle"]),"cutoff_score":None,"protected":frozen,"capped":cat in CAP}
        else:exc_added,exc=fill(group,final,exc_target,"exceptionnelle",exceptional_percentile_eligible,whole_score_groups=True)
        percentile_promoted.update(r["id"] for r in exc_added)
        rem_target=quota(n,275)
        if frozen:
            rem={"requested":rem_target,"added":0,"shortfall":max(0,rem_target-oldcounts["remarquable"]),"cutoff_score":None,"protected":True}
        else:
            rem_added,rem=fill(group,final,rem_target,"remarquable",remarkable_eligible)
            remarkable_promoted.update(r["id"] for r in rem_added)
        new_exc=national+exc_added
        chosen=random.Random("CIMES-category-preview-20261214:"+cat).sample(sorted(new_exc,key=lambda r:r["id"]),min(20,len(new_exc)))
        panels[cat]=[{**r,"rarity":"exceptionnelle","reason":"national_threshold" if r in national else "category_minimum"} for r in chosen]
        after=collections.Counter(final[r["id"]] for r in group)
        details[cat]={"total_named":n,"percentile_eligible":percentile_eligible,"before":oldcounts,"after":after,"national_promotions":len(national),"category_exceptional":exc,"category_remarkable":rem,"new_exceptional":len(new_exc),"new_exceptional_with_photo":sum(r["photo"] for r in new_exc),"new_exceptional_unknown_frwiki":sum(r["heritage_gate"] and r["frwiki"] is None for r in new_exc),"new_exceptional_uncertain_languages":sum(r["language_status"]=="unverified_lower_bound" for r in new_exc),"new_exceptional_zero_languages":sum(r["languages_stored"]==0 for r in new_exc),"new_exceptional_min_score":min((r["score"] for r in new_exc),default=None),"sample_size":len(chosen)}
    if any(LEVELS.index(final[i])<LEVELS.index(before[i]) for i in before):raise ValueError("Unexpected demotion")
    if any(r["protected_summit"] and final[r["id"]]!=before[r["id"]] for r in rows):raise ValueError("Protected summit changed")
    byid={r["id"]:r for r in rows}
    assert all(exceptional_percentile_eligible(byid[i]) for i in percentile_promoted)
    assert all(remarkable_eligible(byid[i]) for i in remarkable_promoted)
    witnesses={name:{**byid[i],"rarity":final[i]} for i,name in WITNESSES.items()}
    for r in rows:
        if final[r["id"]]!=r["old"]:changes.append({**r,"rarity":final[r["id"]]})
    counts=collections.Counter(final.values());castle=sum(final[r["id"]]=="exceptionnelle" for r in rows if r["category"]=="chateau")
    rawcastle=sum(final[r["id"]]=="exceptionnelle" for r in rows if r["raw_category"]=="chateau")
    centers={"Paris":FIXED["Paris"][0],"Grenoble":FIXED["Grenoble"][0],"Quimper":CENTRES["Quimper"],"Arcachon":CENTRES["Arcachon"],"Voves":CENTRES["Les Villages Voveens"],"Bésayes":CENTRES["Besayes"],**CENTERS_EXTRA}
    local={}
    for name,xy in centers.items():
        radii=(8,12) if name=="Saint-Véran" else (6.5,8)
        for km in radii:
            found=[r for r in rows if abs(r["lat"]-xy[0])<km/100 and abs(r["lon"]-xy[1])<km/65 and distance_m(*xy,r["lat"],r["lon"])<=1000*km]
            k=f"{name}_{km}km"
            old=collections.Counter(r["old"] for r in found);new=collections.Counter(final[r["id"]] for r in found)
            local[k]={"center":xy,"radius_km":km,"before":old,"after":new,"new_exceptionals":[{"id":r["id"],"name":r["name"],"category":r["category"]} for r in found if r["old"]!="exceptionnelle" and final[r["id"]]=="exceptionnelle"],"exceptional_summits":sum(r["protected_summit"] and final[r["id"]]=="exceptionnelle" for r in found)}
    photos={t:sum(final[r["id"]]==t and r["photo"] for r in rows) for t in LEVELS}
    gates={"nine_witnesses":all(r["rarity"]=="exceptionnelle" for r in witnesses.values()),"saint_veran_under_10_all_12km":local["Saint-Véran_12km"]["after"].get("exceptionnelle",0)<10,"saint_veran_under_10_summits_12km":local["Saint-Véran_12km"]["exceptional_summits"]<10,"castle_share_under_30":100*castle/counts["exceptionnelle"]<30,"no_demotions":True,"small_heritage_conflicts_zero":not cap_conflicts,"exceptional_floor_pass":all(exceptional_percentile_eligible(byid[i]) for i in percentile_promoted),"remarkable_floor_pass":all(remarkable_eligible(byid[i]) for i in remarkable_promoted),"exact_languages_verified":not any(r["language_status"]=="unverified_lower_bound" for r in rows)}
    report={"atlas_commit":ATLAS,"baseline_digest":CANDIDATE,"candidate_digest":digest(final),"named_cards":len(rows),"all_canonical":len(allrows),"counts":counts,"percentages":{k:round(100*v/len(rows),4) for k,v in counts.items()},"castle_exceptionals":castle,"raw_chateau_exceptionals":rawcastle,"castle_share_pct":round(100*castle/counts["exceptionnelle"],3),"photo_references":photos,"categories":details,"witnesses":witnesses,"local":local,"gates":gates,"language_status":collections.Counter(r["language_status"] for r in rows),"small_heritage_existing_exceptional_conflicts":cap_conflicts,"publication":False,"freeze_ready":False,"explicit_eligible_categories":sorted(ELIGIBLE),"minimum_category_size":MIN_CATEGORY,"exceptional_percentile_min_score":MIN_EXCEPTIONAL_PERCENTILE_SCORE,"remarkable_percentile_min_score":MIN_REMARKABLE_PERCENTILE_SCORE,"exceptional_percentile_excluded_names":["place","square","cours"],"new_exceptional_percentile_count":len(percentile_promoted),"new_remarkable_percentile_count":len(remarkable_promoted),"exceptional_tie_rule":"whole equal-score group only if overshoot is strictly below 20% of minimum; otherwise stop before group","limitations":["No external API calls: unresolved counts use max(0, stored-2), a conservative sensitivity bound, not verified historical language lists.","Observed exclusions subtract from stored historical counts; live count drift remains possible.","Existing candidate tiers preserved, including all qualified summits. No new summit percentile promotion because isolation ranking evidence is not present in this workflow.","Exceptional percentile fill only for explicitly eligible categories with at least 40 named places; national score>=4.25 may still qualify a small category. Whole score-group safeguard and score floors 3.0 exceptional / 1.0 remarkable may leave categories below target. Place/square/cours excluded from exceptional percentile promotion, including names with those prefixes. Small heritage cannot gain exceptionals; prior conflicts reported.","Existing known-negative French heritage evidence blocks new exceptional; unknown French evidence is flagged for review, not assumed verified.","Exceptional percentile boundary uses whole equal-score groups with strict <20% overshoot. Remarkable fill retains score/languages/photo/hash ordering for this preview; review ties before freezing.","Photo reference used only as explicitly requested final substantive tie-break; no rights approval. Freeze existing assignments and decide future tie policy after review.","Biviers and La Morte centers are indicative village centers; Paris and Grenoble use pinned DILA study centers. Counts are straight-line radius, not accessible walking routes.","Saint-Veran 12 km all places and qualified summits shown separately.","No change to live catalogue, app, CW5, earned cards, or qualified Atlas."]}
    if snapshot:
        delta=[{**r,"preview_rarity":approved[r["id"]],"rarity":final[r["id"]]} for r in rows if approved[r["id"]]!=final[r["id"]]]
        delta_counts=collections.Counter(r["preview_rarity"]+" -> "+r["rarity"] for r in delta)
        unknown_new=[{**r,"rarity":final[r["id"]]} for r in rows if r["old"]!="exceptionnelle" and final[r["id"]]=="exceptionnelle" and (r["language_status"]!="snapshot_verified" or r["heritage_gate"] and r["frwiki"] is None)]
        report.update(snapshot={k:snapshot[k] for k in ("source_date","source_sha256","resolved_catalogue_qids","requested_qids","resolved_qids","pending_qids")},approved_preview_digest=digest(approved),changes_vs_approved_preview=dict(delta_counts),changed_rows_vs_approved_preview=len(delta),new_exceptionals_with_unresolved_evidence=len(unknown_new))
        report["limitations"][1]="Verified QIDs use actual snapshot edition counts excluding cebwiki and warwiki, not historical stored counts. Missing QIDs retain the conservative historical estimate, explicitly flagged."
        report["limitations"].append("Snapshot replay is a candidate for review, not a freeze. Changes from the approved 3008-exceptional preview are recorded; unresolved evidence is not verified.")
        (args.output/"changes-vs-approved-preview.json").write_text(json.dumps(delta,ensure_ascii=False,indent=2))
        (args.output/"unresolved-new-exceptionals.json").write_text(json.dumps(unknown_new,ensure_ascii=False,indent=2))
    for name,value in (("summary",report),("candidate-not-live",final),("new-exceptional-panels",panels),("changes-review",changes),("thresholds-preview",{k:{"exceptional":v["category_exceptional"],"remarkable":v["category_remarkable"]} for k,v in details.items()})):
        (args.output/(name+".json")).write_text(json.dumps(value,ensure_ascii=False,indent=2 if name!="candidate-not-live" else None))
    # Boundary evidence queue: candidates near category cutoffs, witnesses,
    # including rejected tied groups. No API requests in this preview.
    boundary=[]
    witness_ids=set(WITNESSES)
    for r in rows:
        meta=details[r["category"]]["category_exceptional"]
        scores=[x for x in (meta.get("cutoff_score"),meta.get("boundary_score")) if x is not None]
        if details[r["category"]]["percentile_eligible"] and exceptional_eligible(r) and not excluded_place(r) and r["score_upper"]>=MIN_EXCEPTIONAL_PERCENTILE_SCORE:scores.append(MIN_EXCEPTIONAL_PERCENTILE_SCORE)
        scores=[s for s in scores if s>=MIN_EXCEPTIONAL_PERCENTILE_SCORE]
        if r["id"] in witness_ids or (scores and any(abs(r["score"]-s)<=.25 or r["score"]<=s<=r["score_upper"] for s in scores)):
            if r["qid"] and r["language_status"]=="unverified_lower_bound":
                boundary.append({"id":r["id"],"qid":r["qid"],"category":r["category"],"score_lower":r["score"],"score_upper":r["score_upper"],"witness":r["id"] in witness_ids})
    (args.output/"wikidata-boundary-pending.json").write_text(json.dumps(boundary,ensure_ascii=False,separators=(",",":")))
    tag="LANGUES-VERIFIEES-PROVISOIRE" if snapshot else "PLANCHERS-PROVISOIRE"
    csvpath=args.output/f"rarete-geolocalisee-{tag}.csv"
    with csvpath.open("w",encoding="utf-8",newline="") as f:
        writer=csv.writer(f);writer.writerow(["id","lat","lon","rarity","name","category","named","family","score","photo_reference","rarity_before","score_upper","language_status"]+(["rarity_approved_preview","frwiki"] if snapshot else []))
        for r in sorted(allrows,key=lambda r:r["id"]):
            writer.writerow([r["id"],r["lat"],r["lon"],final.get(r["id"],"classique"),r["name"],r["category"],int(not r["unnamed"]),r["family"],r["score"],int(r["photo"]),r["old"],r["score_upper"],r["language_status"]]+([approved.get(r["id"],"classique"),r["frwiki"]] if snapshot else []))
    with zipfile.ZipFile(args.output/f"cimes-rarete-geolocalisee-{tag}.zip","w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        z.write(csvpath,csvpath.name)
    csvpath.unlink()
    report["boundary_language_review_rows"]=len(boundary)
    report["boundary_language_review_qids"]=len({r["qid"] for r in boundary})
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print("CATEGORY_RARITY_PREVIEW",json.dumps({k:v for k,v in report.items() if k not in ("categories","witnesses","local")},ensure_ascii=False),flush=True)
    print("CATEGORY_RARITY_CATEGORIES",json.dumps(details,ensure_ascii=False),flush=True)
    print("CATEGORY_RARITY_WITNESSES",json.dumps(witnesses,ensure_ascii=False),flush=True)
    print("CATEGORY_RARITY_LOCAL",json.dumps(local,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
