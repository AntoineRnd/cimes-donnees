"""Two-lever rarity simulation, using qualified immutable Atlas V1 and minimal correction.
No publication, no change to the minimal castle tiers or qualified summit tiers.
"""
import argparse,collections,json,math,pathlib,re,sys,unicodedata
from photo_priority_audit import load_registry,catalogue,canonicalize,rarity,has_photo,LEVELS,ATLAS,digest
from photo_reference_proposals import distance_m,request,WIKIDATA
from photo_national_batch import batches,claims
from photo_rarity_minimal import heritage
MINIMAL="25c8c02062f66a06d691ed170b6708df8d93c3585237fa1cd0186895433bd08b"
WIT={"Lac d'Annecy":"a4781067","Lac du Bourget":"a148891","Gouffre de Padirac":"w298347560","Col du Galibier":"n5541498001","Pointe du Raz":"n1690285339","Cascade de Sillans":"n1325415159","Opéra Garnier":"a109334912"}
WIT_TEXT={"Saut du Doubs":"saut du doubs","Cap Blanc-Nez":"cap blanc nez"}
def norm(s):return " ".join(re.sub(r"[^a-z0-9]+"," ",unicodedata.normalize("NFKD",s.casefold()).encode("ascii","ignore").decode()).split())
def wiki_increment(sl):
    v=.5*math.log2(1+max(0,int(sl or 0)))
    return min(3,v)-min(2,v)
def natural_increment(p):
    c=p.get("c");t=p.get("t2");n=norm(p.get("n") or "")
    if p.get("unnamed"):return 0,None
    if c=="cascade":return .5,"cascade"
    if c=="grotte" and re.search(r"\b(gouffre|aven)\b",n):return .5,"gouffre"
    if t=="cap":return .5,"cap_pointe"
    if c in ("site","curiosite","gorge") and p.get("f")=="nature" and re.search(r"\b(gorge|gorges|canyon)\b",n):return .5,"gorges"
    # Large reservoirs and natural lakes use the same area criterion.
    # No guessed area or origin; lake identity comes from the corrected catalogue.
    if c=="lac" and float(p.get("ha") or 0)>=100:
        return .5,"large_lake_100ha"
    return 0,None
# Wikidata P2046 area: hectare, square kilometre, square metre.
AREA_UNITS={"Q35852":1.0,"Q712226":100.0,"Q25343":0.0001}
def lake_area_ha(entity):
    values=[]
    for value in claims(entity,"P2046"):
        if not isinstance(value,dict):continue
        unit=str(value.get("unit","")).rsplit("/",1)[-1]
        try:amount=float(value.get("amount",0))*AREA_UNITS[unit]
        except (KeyError,ValueError,TypeError):continue
        if math.isfinite(amount) and amount>0:values.append(amount)
    # Conflicting values are not silently maximised. Use the smallest reported area.
    return min(values,default=None)
def proposal(p,old,old_score,generic,is_summit):
    if old==2 or is_summit or p.get("unnamed") or generic or not (p.get("n") or "").strip() or p.get("c")=="chateau" or p.get("t2") in ("chateau","manoir","hotel_particulier"):
        return old_score,[],False
    w=wiki_increment(p.get("sl"));n,kind=natural_increment(p)
    new=round(old_score+w+n,3)
    reasons=(["wiki_cap_3"] if w else [])+([kind] if n else [])
    return new,reasons,bool(reasons and new>=4.25)
def main():
    a=argparse.ArgumentParser()
    for arg in ("atlas-root","qualified-scripts","minimal","direct","previous","cplus"):
        a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--output",type=pathlib.Path,default=pathlib.Path("rarity-two-levers"))
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(args.qualified_scripts.resolve()))
    from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,REVIEW_TYPES,FIXED
    from rarete_atlas_staging import load,digest as original_digest
    from rarete_territoriale_simulation import summit,GEN_ALL
    levels,aliases,overrides,m=load_registry(args.atlas_root)
    mini=json.loads((args.minimal/"candidate-not-live.json").read_text())
    if digest(mini)!=MINIMAL or set(mini)!=set(levels):raise ValueError("Wrong minimal rarity map")
    direct=json.loads((args.direct/"report.json").read_text())
    reject={r["id"] for r in json.loads((args.direct/"rejected.json").read_text())}
    if direct["differencesFromReviewed74"] or len(reject)!=91:raise ValueError("Wrong direct identity correction")
    prev=json.loads((args.previous/"summary.json").read_text())
    if prev["atlas_commit"]!=ATLAS or prev["api_failures"]:raise ValueError("Wrong prior evidence")
    fr=json.loads((args.previous/"frwiki-evidence.json").read_text())
    cprev=json.loads((args.cplus/"changes-review.json").read_text())
    panel=[r for r in cprev if r["scenarios"]["baseline"]["rarity"]=="remarquable" and r["scenarios"]["Cplus_moderate"]["rarity"]=="exceptionnelle" and r["category"] not in ("chateau","manoir","hotel_particulier","sommet")]
    if len(panel)!=686 or sum(r["photo"] for r in panel)!=671:raise ValueError("Prior panel mismatch")
    source,_,_,conflicts=load(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Source conflicts")
    base=json.loads((args.atlas_root/"enrichi/rarete/rarete-par-lieu-corrigee.json").read_text())
    if original_digest(base)!=BASE or len(base)!=181741:raise ValueError("Wrong historic score source")
    scored,type_base,bonus,_=historical_scores(source,base)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Catalogue conflicts")
    # Only lakes that could cross the unchanged threshold with the +0.5
    # bonus need extra area evidence. Never promote on a name alone.
    canonical=list(canonicalize(raw,regions,aliases,overrides,True))
    lake_qids=set()
    for i,p,ids,rs in canonical:
        if p.get("c")!="lac" or i in reject or not p.get("wd") or float(p.get("ha") or 0)>0 or mini.get(i)=="exceptionnelle":continue
        score=type_base(p)+bonus(p)+memorial_bonus(p,type_base)+wiki_increment(p.get("sl"))
        if score+.5>=4.25:lake_qids.add(p["wd"])
    lake_area={};area_failures=[]
    for part in batches(sorted(lake_qids),40):
        try:
            d=request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(part),"props":"claims","format":"json"})
            for q in part:
                lake_area[q]=lake_area_ha(d.get("entities",{}).get(q,{}))
        except (OSError,ValueError,RuntimeError) as e:
            area_failures.append({"qids":part,"error":str(e)[:200]})
    rows=[];query=set()
    for i,p,ids,rs in canonical:
        old=LEVELS.index(mini.get(i,"classique"))
        v=dict(p)
        if i in REVIEW_TYPES:v["c"],v["t2"]=REVIEW_TYPES[i]
        if i in reject:v.update(sl=0,wd=None,wp=None,wikipedia=None)
        if v.get("c")=="lac" and not float(v.get("ha") or 0) and lake_area.get(v.get("wd")) is not None:v["ha"]=lake_area[v["wd"]]
        is_summit=summit(v) or i in overrides
        score=round(type_base(v)+bonus(v)+memorial_bonus(v,type_base),3)
        new,reasons,eligible=proposal(v,old,score,scored.get(i,{}).get("gen",False) or bool(GEN_ALL.fullmatch((v.get("n") or "").strip())),is_summit)
        if eligible and heritage(v,is_summit) and v.get("wd") and v["wd"] not in fr:query.add(v["wd"])
        rows.append((i,p,v,old,is_summit,score,new,reasons,eligible))
    if len(rows)!=185285:raise ValueError("Wrong catalogue size")
    failures=list(area_failures)
    for part in batches(sorted(query),40):
        try:
            d=request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(part),"props":"sitelinks","sitefilter":"frwiki","format":"json"})
            for q in part:
                e=d.get("entities",{}).get(q)
                if e is not None and "missing" not in e:fr[q]=bool(e.get("sitelinks",{}).get("frwiki",{}).get("title"))
        except (OSError,ValueError,RuntimeError) as e:
            failures.append({"qids":part,"error":str(e)[:200]})
    final=dict(mini);changes=[];held=[];witnesses=collections.defaultdict(list)
    by={s:collections.defaultdict(collections.Counter) for s in ("before","after")}
    cats={s:collections.Counter() for s in by};paris={s:collections.Counter() for s in by}
    local={s:collections.defaultdict(collections.Counter) for s in by}
    smaller=collections.Counter()
    for i,p,v,old,is_summit,score,new,reasons,eligible in rows:
        f=fr.get(v.get("wd"))
        t=old
        if eligible:
            if heritage(v,is_summit) and f is not True:
                held.append({"id":i,"name":p.get("n"),"qid":v.get("wd"),"frwiki":f,"score":new})
            else:
                t=2
        if is_summit and t!=old:raise ValueError("Summit changed")
        if (v.get("c")=="chateau" or v.get("t2") in ("chateau","manoir","hotel_particulier")) and t!=old:raise ValueError("Castle changed")
        if i in final:final[i]=LEVELS[t]
        if t!=old:
            changes.append({"id":i,"name":p.get("n"),"category":v.get("c"),"subtype":v.get("t2"),"qid":v.get("wd"),"frwiki":f,"sl":v.get("sl",0),"ha":v.get("ha"),"old":LEVELS[old],"old_score":score,"new_score":new,"reasons":reasons,"photo":has_photo(p)})
            if v.get("c")=="lac":smaller["lake_under_100ha" if float(v.get("ha") or 0)<100 else "lake_100ha_or_more"]+=1
            if v.get("c")=="cascade":smaller["cascade_promoted"]+=1;smaller["cascade_height_unknown" if not v.get("height") else "cascade_height_field_present"]+=1
        for label,target in WIT.items():
            if i==aliases.get(target,target):witnesses[label].append({"id":i,"name":p["n"],"before":LEVELS[old],"after":LEVELS[t],"score":score,"new_score":new,"sl":v.get("sl"),"ha":v.get("ha"),"photo":has_photo(p),"reasons":reasons})
        for label,needle in WIT_TEXT.items():
            if needle in norm(p.get("n") or ""):
                witnesses[label].append({"id":i,"name":p["n"],"category":v.get("c"),"before":LEVELS[old],"after":LEVELS[t],"score":score,"new_score":new,"sl":v.get("sl"),"photo":has_photo(p),"reasons":reasons})
        near=[city for city,(xy,_,_) in FIXED.items() if distance_m(*xy,p["lat"],p["lon"])<=8000]
        for s,tier in (("before",old),("after",t)):
            l=LEVELS[tier];z=by[s][l];z["total"]+=1;z["photo_reference"]+=has_photo(p);z["description_field"]+=bool(p.get("desc"))
            if tier==2:cats[s][v.get("c") or "unknown"]+=1
            for city in near:
                local[s][city][l]+=1
                if city=="Paris" and tier==2:paris[s][v.get("c") or "unknown"]+=1
    for s in by:
        for v in by[s].values():v["photo_pct"]=round(100*v["photo_reference"]/v["total"],2)
    if set(final)!=set(mini):raise ValueError("Card set changed")
    counts=collections.Counter(final.values());pct=100*counts["exceptionnelle"]/len(final)
    witness_ok={k:any(x["after"]=="exceptionnelle" for x in witnesses[k]) for k in (*WIT,*WIT_TEXT)}
    report={"atlas_commit":ATLAS,"minimal_digest":MINIMAL,"candidate_digest":digest(final),"named_cards":len(final),"counts":counts,"exceptional_pct":round(pct,4),
            "castle_share_pct":round(100*cats["after"]["chateau"]/counts["exceptionnelle"],4),
            "levels":by,"categories":cats,"local_8km":local,"paris_categories":paris,"promotions":len(changes),"promotions_with_photo":sum(x["photo"] for x in changes),
            "promotions_by_category":collections.Counter(x["category"] for x in changes),"promotions_by_rule":collections.Counter(y for x in changes for y in x["reasons"]),
            "small_nature_checks":smaller,"lake_area_evidence":{"qids_requested":len(lake_qids),"with_area":sum(x is not None for x in lake_area.values()),"area_by_qid":lake_area},"witnesses":dict(witnesses),"witness_pass":witness_ok,"held_heritage":len(held),"new_qids_requested":len(query),"api_failures":failures,
            "prior_panel":{"total":len(panel),"photo":sum(r["photo"] for r in panel),"rules":collections.Counter(r["scenarios"]["Cplus_moderate"]["reason"] for r in panel)},
            "gates":{"target_2_to_2_5_pct":2<=pct<=2.5,"all_nine_witnesses":all(witness_ok.values()),"castle_under_30":100*cats["after"]["chateau"]/counts["exceptionnelle"]<30},
            "publication":False,"limitations":["No forced promotion or quota; all witness checks are diagnostics.","Castle and summit tiers retained exactly.","Lake area >=100ha, including reservoirs; catalogue area or Wikidata P2046 converted to hectares. No area guessed; conflicting values use minimum.","Cascade height often unavailable: report unknown; no claim that promoted cascades are all large.","Photo reference presence not verified license or subject.","Paris reported nationally without a special geographic ceiling."]}
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (args.output/"promotions-review.json").write_text(json.dumps(changes,ensure_ascii=False,separators=(",",":")))
    (args.output/"held-heritage.json").write_text(json.dumps(held,ensure_ascii=False,separators=(",",":")))
    (args.output/"candidate-not-live.json").write_text(json.dumps(final,ensure_ascii=False,separators=(",",":")))
    print("TWO_LEVERS",json.dumps(report,ensure_ascii=False),flush=True)
    if failures:raise SystemExit(2)
if __name__=="__main__":main()
