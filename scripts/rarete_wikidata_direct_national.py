"""Replay the accepted direct-type policy on national cached evidence.
Unknown or mixed types are retained and explicitly reported, never guessed.
The historic transitive P279 report is an evidence input, not a release gate.
"""
import argparse,collections,json,pathlib
from rarete_aplusplus_comparison import BASE,historical_scores,memorial_bonus,qualified_summit,REVIEW_TYPES
from rarete_atlas_staging import load,digest,write
from rarete_territoriale_simulation import L,summit
from rarete_identity_isolation_sensitivity import DIRECT,incompatible
def main():
    a=argparse.ArgumentParser()
    for arg in ("candidate","old-audit","isolation","out"):a.add_argument("--"+arg,type=pathlib.Path,required=True)
    a.add_argument("--source",type=pathlib.Path,default=pathlib.Path("enrichi"));a=a.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    source,_,_,conflicts=load(a.source);assert not conflicts
    base=json.loads((a.source/"rarete/rarete-par-lieu-corrigee.json").read_text())
    before=json.loads((a.candidate/"rarity-candidate-reviewed-not-live.json").read_text())
    assert digest(base)==BASE and set(base)==set(before) and len(before)==181741
    assert digest(before)=="0988367b065072ee8f50bab177e0279226aa259c883888160708020d4e858713"
    old=json.loads((a.old_audit/"report.json").read_text())
    cache=json.loads((a.old_audit/"wikidata-type-cache.json").read_text())["items"]
    assert old["candidateSha256"]==digest(before)
    assert old["qidsResponded"]==old["qidsPlanned"]==len(cache)==32795
    recent=json.loads((a.isolation/"identity-evidence.json").read_text())
    assert not recent["failed"]
    prior=json.loads((a.isolation/"identity-recheck.json").read_text())
    assert len(prior)==1746
    scored,type_base,bonus,_=historical_scores(source,base)
    accepted=dict(before);changes=[];unknown=[];mixed=[];reject=[]
    for k in sorted(before):
        p=dict(source[k]);q=p.get("wd")
        if not ((p.get("sl") or 0)>0 or summit(p)):continue
        if not q:
            if (p.get("sl") or 0)>0:unknown.append({"id":k,"name":p["n"],"qid":q,"reason":"no-qid"})
            continue
        ev=recent["items"].get(q,cache.get(q))
        types=(ev or {}).get("types",[])
        if not types:
            unknown.append({"id":k,"name":p["n"],"qid":q,"reason":"no-direct-type"})
            continue
        bad=[t for t in types if t in DIRECT and incompatible(p,DIRECT[t])]
        if not bad:continue
        if len(bad)!=len(types):
            mixed.append({"id":k,"name":p["n"],"qid":q,"types":types,"badTypes":bad})
            continue
        if k in REVIEW_TYPES:p["c"],p["t2"]=REVIEW_TYPES[k]
        p.update(sl=0,wd=None,wp=None,wikipedia=None)
        score=round(type_base(p)+bonus(p)+memorial_bonus(p,type_base),3)
        cap=max(int(qualified_summit(p)),2 if score>=4.25 and not scored[k]["gen"] else 1 if score>=2 else 0)
        accepted[k]=L[min(L.index(before[k]),cap)]
        row={"id":k,"name":p["n"],"qid":q,"directTypes":types,"before":before[k],"after":accepted[k]}
        reject.append(row)
        if accepted[k]!=before[k]:changes.append(row)
    assert all(L.index(accepted[k])<=L.index(before[k]) for k in before)
    old_changes={r["id"]:r["newAfter"] for r in prior if r["before"]!=r["newAfter"]}
    new_changes={r["id"]:r["after"] for r in changes}
    differences=[{"id":k,"name":source[k]["n"],"prior":old_changes.get(k,before[k]),"national":new_changes.get(k,before[k])} for k in sorted(set(old_changes)|set(new_changes)) if old_changes.get(k,before[k])!=new_changes.get(k,before[k])]
    report={"status":"national-direct-type-replay-not-live","candidateSha256":digest(before),"nationalCandidateSha256":digest(accepted),"total":len(before),"qidsCached":len(cache),"legacyUnknownQIDs":old["unknownQIDs"],"unknownRetained":len(unknown),"mixedRetained":len(mixed),"confirmedIncompatible":len(reject),"changes":len(changes),"transitions":dict(collections.Counter(r["before"]+"->"+r["after"] for r in changes)),"differencesFromReviewed74":len(differences),"counts":dict(collections.Counter(accepted.values())),"policy":"exact incompatible direct P31 only; no P279 exclusion; retain unresolved and mixed; any changes beyond reviewed scope require review"}
    write(a.out/"report.json",report);write(a.out/"national-direct-candidate-not-live.json",accepted)
    write(a.out/"changes.json",changes);write(a.out/"rejected.json",reject);write(a.out/"unknown-retained.json",unknown);write(a.out/"mixed-retained.json",mixed);write(a.out/"differences-from-reviewed.json",differences)
    print("CIMES_WIKIDATA_DIRECT_NATIONAL",json.dumps(report,ensure_ascii=False),flush=True)
    for row in differences[:30]:print("CIMES_WIKIDATA_DIRECT_DIFFERENCE",json.dumps(row,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
