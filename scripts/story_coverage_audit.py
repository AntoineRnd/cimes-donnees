"""Read-only Son histoire coverage inventory on frozen 2026-12-14 rarity.
A source lead is not a verified historical text or publication approval.
No API calls, new places, rarity change, app or CW5 writes.
"""
import argparse,collections,json,pathlib,re,html
from photo_priority_audit import ATLAS,read,digest,load_registry,catalogue,canonicalize
# Prioritize tangible cultural heritage. Natural places can still have
# an interesting history, but absence of a story is not a quality defect.
MATERIAL={"chateau","fort","eglise","chapelle","mosquee","synagogue","temple","monument","memorial","musee","ruines","phare","moulin","pont","porte","tour","manoir","hotel_particulier","sculpture","art_urbain","lavoir","calvaire","croix","fontaine","oratoire","petit_patrimoine"}
NATURE={"sommet","col","colline","lac","cascade","cap","dune","plage","reserve","arbre","source","gorge","foret","riviere","glacier"}
def story_scope(p):
    c=p.get("c");t=p.get("t2");f=p.get("f")
    if c in MATERIAL or t in MATERIAL:return "patrimoine_materiel"
    if c in NATURE or (f=="nature" and c not in {"site","curiosite","grotte","parc","belvedere"}):return "nature_facultative"
    # Mixed sites, caves, viewpoints, gardens etc. may have archaeology,
    # engineering, designed landscapes or documented cultural history.
    return "mixte_a_examiner"

def frozen(contract,replay,unresolved):
    if digest(replay)!=contract["source"]["canonical_json_sha256"]:raise ValueError("Wrong pinned replay")
    result=dict(replay);holds=contract["manual_holds"]
    if len(holds)!=8 or set(holds)!={r["id"] for r in unresolved}:raise ValueError("Wrong unresolved holds")
    for i in holds:
        if result[i]!=contract["manual_holds_expected_before"]:raise ValueError("Unexpected hold tier")
        result[i]=contract["manual_holds_after"]
    if digest(result)!=contract["frozen_registry_sha256"] or dict(collections.Counter(result.values()))!=contract["counts"]:raise ValueError("Frozen rarity mismatch")
    return result
def clean_text(value):
    if not isinstance(value,str):return ""
    return " ".join(html.unescape(re.sub(r"<[^>]*>"," ",value)).split())
def classify(p,ids,dt,sites,rejected):
    # Existing desc presence is merely an inventory, not evidence of rights,
    # identity, history, accuracy or adequate prose.
    text=clean_text(p.get("desc"))
    valid_qid=p.get("wd") if not rejected else None
    if not isinstance(valid_qid,str) or not re.fullmatch(r"Q\d+",valid_qid):valid_qid=None
    evidence=sites.get(valid_qid)
    indexed=sorted(set(ids)&dt)
    return {"description_chars":len(text),"description_present":bool(text),"description_120_chars":len(text)>=120,
            "qid":valid_qid,"frwiki_verified_snapshot":evidence is not None and "frwiki" in evidence,
            "other_wikipedia_snapshot":bool(evidence and set(evidence)-{"frwiki","cebwiki","warwiki"}),
            "datatourisme_index_ids":indexed,"datatourisme_index_present":bool(indexed),
            "identity_rejected":rejected}
def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","replay","snapshot","direct","output"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    contract=read(pathlib.Path("docs/rarete-registre-fige-V1.json"))
    if contract["atlas_commit"]!=ATLAS:raise ValueError("Wrong Atlas")
    rarity=frozen(contract,read(args.replay/"candidate-not-live.json"),read(args.replay/"unresolved-new-exceptionals.json"))
    levels,aliases,overrides,_=load_registry(args.atlas_root)
    if set(levels)!=set(rarity):raise ValueError("Canonical registry mismatch")
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Catalogue conflicts")
    reject={r["id"] for r in read(args.direct/"rejected.json")}
    if len(reject)!=91:raise ValueError("Wrong identity audit")
    snap=read(args.snapshot/"summary.json")
    if snap["source_sha256"]!="c1a9784398b5cb85ea978ebf6134669e606bc43cfa8e8a03a38fa0cc9b492a12":raise ValueError("Wrong snapshot")
    sites=read(args.snapshot/"sitelink-evidence.json")
    if len(sites)!=snap["resolved_catalogue_qids"]:raise ValueError("Incomplete evidence")
    index=read(pathlib.Path("scripts/story_datatourisme_index.json"))
    dt=set(index["ids"])
    if len(dt)!=3458:raise ValueError("Unexpected overlay")
    metrics=collections.defaultdict(collections.Counter);categories=collections.defaultdict(collections.Counter);scopes=collections.defaultdict(collections.Counter)
    records=[];missing_material=[];seen=set();named_seen=set();overlay_matches=set()
    for i,p,ids,rs in canonicalize(raw,regions,aliases,overrides,True):
        seen.add(i)
        if i not in rarity:continue
        named_seen.add(i);tier=rarity[i]
        row=classify(p,ids,dt,sites,i in reject)
        overlay_matches.update(row["datatourisme_index_ids"])
        m=metrics[tier];cat=categories[(tier,p.get("c") or "unknown")];scope=story_scope(p)
        for counter in (m,cat,scopes[(tier,scope)]):
            counter["total"]+=1
            for key in ("description_present","description_120_chars","frwiki_verified_snapshot","other_wikipedia_snapshot","datatourisme_index_present","identity_rejected"):
                counter[key]+=int(row[key])
            counter["description_missing"]+=int(not row["description_present"])
            counter["no_identified_text_lead"]+=int(not (row["description_present"] or row["frwiki_verified_snapshot"] or row["other_wikipedia_snapshot"] or row["datatourisme_index_present"]))
            counter["missing_description_with_frwiki"]+=int(not row["description_present"] and row["frwiki_verified_snapshot"])
            counter["missing_description_with_datatourisme"]+=int(not row["description_present"] and row["datatourisme_index_present"])
        if scope=="patrimoine_materiel" and tier in {"remarquable","classique"} and not row["description_present"]:
            missing_material.append({"id":i,"name":p.get("n"),"category":p.get("c"),"subtype":p.get("t2"),"lat":p["lat"],"lon":p["lon"],"rarity":tier,"regions":rs,**row})
        if tier=="exceptionnelle" or tier=="remarquable" and not row["description_present"]:
            records.append({"id":i,"name":p.get("n"),"category":p.get("c"),"lat":p["lat"],"lon":p["lon"],"regions":rs,"rarity":tier,"story_scope":scope,**row,
            "priority":({"patrimoine_materiel":0,"mixte_a_examiner":3,"nature_facultative":6}[scope]+(0 if tier=="exceptionnelle" and not row["description_present"] else 1 if tier=="exceptionnelle" else 2)),
            "status":"optional_if_documented" if scope=="nature_facultative" else "source_review_required"})
    if len(seen)!=contract["all_canonical"] or named_seen!=set(rarity) or {k:v["total"] for k,v in metrics.items()}!=contract["counts"]:raise ValueError("Coverage counts mismatch")
    records.sort(key=lambda r:(r["priority"],r["description_chars"],r["id"]))
    report={"status":"inventory-not-publication","registry_sha256":digest(rarity),"by_rarity":{k:dict(v) for k,v in metrics.items()},
            "by_category":{tier:{c:dict(v) for (t,c),v in categories.items() if t==tier} for tier in metrics},
            "by_story_scope":{tier:{s:dict(v) for (t,s),v in scopes.items() if t==tier} for tier in metrics},
            "scope_policy":"Material cultural heritage first. Natural stories optional; mixed places reviewed individually. No existing story removed.",
            "overlay_index_ids":len(dt),"overlay_matched_ids":len(overlay_matches),"overlay_unmatched_ids":sorted(dt-overlay_matches),
            "wikipedia_snapshot_date":snap["source_date"],"approved_texts":0,
            "limitations":["Description presence and length are proxies only, not validation of historical content or licensing.","DATAtourisme coverage is based on the pinned existing overlay index; actual source record and identity must be revalidated before reuse.","Wikipedia sitelinks indicate article existence on the dated snapshot, not content adequacy or source rights.","POP matching is not yet performed; no live source queries. No automatic publication."]}
    missing_material.sort(key=lambda r:(r["rarity"]!="remarquable",not r["frwiki_verified_snapshot"],not r["datatourisme_index_present"],r["id"]))
    report["missing_material_lower_tiers"]=len(missing_material)
    for name,value in (("summary",report),("review-queue",records),("missing-material",missing_material)):
        (args.output/(name+".json")).write_text(json.dumps(value,ensure_ascii=False,indent=2 if name=="summary" else None))
    print("STORY_COVERAGE",json.dumps({k:v for k,v in report.items() if k not in ("by_category","overlay_unmatched_ids")},ensure_ascii=False),flush=True)
if __name__=="__main__":main()
