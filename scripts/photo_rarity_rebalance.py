"""Compare exceptional rarity gates, never publish or recalculate earned cards.
Inputs: qualified immutable Atlas V1 catalogue and registry, Wikimedia sitelinks.
A = strict French article; B = French article with selectivity for castles;
C = B with a documented non-French notoriety exception and independent natural
or cultural promotion candidates. All thresholds are simulation hypotheses.
"""
import argparse
import collections
import json
import pathlib
import re
from photo_priority_audit import load_registry,catalogue,canonicalize,rarity,has_photo,LEVELS,ATLAS
from photo_reference_proposals import request,WIKIDATA,distance_m
from photo_national_batch import batches

NATURAL={"sommet","cascade","lac","grotte","belvedere","reserve","dune","cap","col","site"}
CULTURAL={"monument","eglise","chapelle","pont","phare","musee","tour","porte","abbaye","fort"}
CAMPS={"Grenoble":(45.1885,5.7245),"Biviers":(45.233,5.803),"Saint-Veran":(44.702,6.868),"Paris":(48.8566,2.3522),"Bésayes":(44.964,5.077)}
SCENARIOS=("baseline","A_frwiki_strict","B_castle_selective","C_balanced")
def qid(p):
    q=p.get("wd")
    return q if isinstance(q,str) and re.fullmatch(r"Q\d+",q) else None

def category(p):
    return p.get("t2") if p.get("t2") in ("phare","dune","cap","manoir","hotel_particulier","musee") else p.get("c") or "unknown"

def languages(p):
    try:return max(0,int(p.get("sl") or 0))
    except (ValueError,TypeError):return 0

def potential(p):
    # No photo-dependent promotion. A published category or large altitude alone
    # is not sufficient. Existing remarkable tier plus significant notoriety.
    return category(p) in NATURAL|CULTURAL and languages(p)>=8 and not p.get("unnamed") and bool(qid(p))

def evaluate(p,old,fr):
    cat=category(p);sl=languages(p);mh=p.get("mh") or 0
    if old!=2:
        return (old,old,old,2 if old==1 and potential(p) and fr is True else old)
    # Unknown or absent QID is never silently treated as verified lack of French article.
    a=1 if fr is False else 2
    castle=cat in ("chateau","manoir","hotel_particulier")
    castle_supported=sl>=5 or (mh==2 and sl>=3)
    b=1 if castle and fr is not None and not castle_supported else a
    # Preserve international or genuinely singular heritage for review, not photos.
    c=2 if fr is False and sl>=8 and (not castle or castle_supported) else b
    return (old,a,b,c)

def summary(rows,states):
    result={}
    for j,s in enumerate(SCENARIOS):
        by=collections.defaultdict(collections.Counter);cats=collections.defaultdict(collections.Counter)
        local={k:collections.Counter() for k in CAMPS};trans=collections.Counter()
        for i,p,old in rows:
            t=states[i][j];l=LEVELS[t];c=category(p)
            v=by[l];v["total"]+=1;v["photo_reference"]+=has_photo(p);v["description_field"]+=bool(p.get("desc"))
            cats[l][c]+=1;trans[LEVELS[old]+"->"+l]+=1
            if p.get("lat") is not None and p.get("lon") is not None:
                for camp,(lat,lon) in CAMPS.items():
                    if distance_m(lat,lon,p["lat"],p["lon"])<=8000:local[camp][l]+=1
        for v in by.values():
            v["photo_pct"]=round(100*v["photo_reference"]/v["total"],2)
            v["share_pct"]=round(100*v["total"]/len(rows),2)
        result[s]={"by_rarity":by,"categories":cats,"transitions":trans,"camps_8km":local}
    return result

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--atlas-root",type=pathlib.Path,required=True)
    a.add_argument("--output",type=pathlib.Path,default=pathlib.Path("rarity-photo-simulation"))
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    levels,aliases,overrides,m=load_registry(args.atlas_root)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Catalogue conflicts")
    rows=[];query=set()
    for i,p,ids,rs in canonicalize(raw,regions,aliases,overrides,True):
        level=rarity(i,p,levels)
        if level not in LEVELS:raise ValueError("Unclassified Atlas ID")
        old=LEVELS.index(level);rows.append((i,p,old))
        if (old==2 or old==1 and potential(p)) and qid(p):query.add(qid(p))
    if len(rows)!=185285:raise ValueError("Unexpected frozen Atlas count")
    fr={};errors=[]
    for part in batches(sorted(query),40):
        try:
            d=request(WIKIDATA,{"action":"wbgetentities","ids":"|".join(part),"props":"sitelinks","sitefilter":"frwiki","format":"json"})
            for q in part:
                e=d.get("entities",{}).get(q)
                if e is not None and "missing" not in e:fr[q]=bool(e.get("sitelinks",{}).get("frwiki",{}).get("title"))
        except (OSError,ValueError,RuntimeError) as e:
            errors.append({"qids":part,"error":str(e)[:200]})
        if len(fr)%400==0:print("Verified Wikidata sitelinks",len(fr),flush=True)
    (args.output/"frwiki-evidence.json").write_text(json.dumps(fr,separators=(",",":")))
    states={i:evaluate(p,old,fr.get(qid(p))) for i,p,old in rows}
    changes=[];evidence=collections.Counter();castle=collections.Counter()
    for i,p,old in rows:
        f=fr.get(qid(p));t=states[i]
        if old==2:
            evidence[str(f)]+=1
            if category(p) in ("chateau","manoir","hotel_particulier"):castle[str(f)]+=1
        if any(v!=old for v in t) or (old==2 and f is not True):
            changes.append({"id":i,"name":p.get("n"),"category":category(p),"lat":p.get("lat"),"lon":p.get("lon"),"qid":qid(p),"frwiki":f,"sl":languages(p),"mh":p.get("mh"),"photo":has_photo(p),"levels":dict(zip(SCENARIOS,(LEVELS[v] for v in t)))})
    report={"atlas_commit":ATLAS,"catalogue_count":len(rows),"publication":False,"requested_qids":len(query),"verified_qids":len(fr),
            "exceptional_frwiki":dict(evidence),"castle_frwiki":dict(castle),"api_failures":errors,
            "rules":{"A":"demote confirmed absence of FR article","B":"A plus castle-specific notoriety (5 languages or classified MH + 3 languages)","C":"B plus international evidence >=8 languages; promote existing remarkable non-castle candidates with >=8 languages and verified French article"},
            "limitations":["Unknown FR article status retained in A/B/C for review","No photo-based rarity changes, no automatic quota filling","Promotion candidates require product review; natural site category may be generic","Historic acquired card rarity is not edited","Photo field coverage not photo licensing or quality"],
            "scenarios":summary(rows,states)}
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (args.output/"changes-review.json").write_text(json.dumps(changes,ensure_ascii=False,separators=(",",":")))
    print("RARITY_SIMULATION",json.dumps(report,ensure_ascii=False),flush=True)
    if errors:raise SystemExit(2)
if __name__=="__main__":main()
