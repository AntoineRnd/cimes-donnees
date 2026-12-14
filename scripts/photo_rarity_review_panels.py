"""Review-only family calibration from the completed national rarity diagnosis.
No new tiers are written. No quotas. A +0.5 col scenario and illustrative
+0.25/+0.5 base increments for other categories, with deterministic panels.
"""
import argparse,collections,hashlib,json,math,pathlib
from photo_rarity_diagnostic import CANDIDATE,WITNESSES,wiki_bonus

def live_score(r):
    n=r.get("languages_live_filtered")
    if n is None:
        if r.get("languages_stored")!=0:return None
        n=0
    return round(r["base"]+r["mh_bonus"]+(r["memorial_bonus"] if n>=3 else 0)+wiki_bonus(n)+r["nature_bonus"],3)

def mutable(r):
    return not (r["castle_protected"] or r["summit_protected"] or r["generic"])

def gate_pass(r):
    return not r["heritage_gate"] or r["frwiki"] is True

def would_promote(r,increment):
    old=r.get("total_filtered")
    return (r["current_rarity"]!="exceptionnelle" and mutable(r) and gate_pass(r)
            and old is not None and 3.75<=old<4.25 and round(old+increment,3)>=4.25)

def hashkey(r):
    return hashlib.sha256(("cimes-family-review-v1:"+r["id"]).encode()).hexdigest()

def select_examples(rows,n=20):
    # Alternate distance-to-threshold bands and Paris / outside Paris.
    # No selection by name, photographic attractiveness, or prior preference.
    groups=collections.defaultdict(list)
    for r in rows:
        band=min(3,int((r["total_filtered"]-3.75)*8))
        groups[(band,bool(r["paris_8km"]))].append(r)
    qs=[collections.deque(sorted(group,key=hashkey)) for _,group in sorted(groups.items())]
    chosen=[]
    while qs and len(chosen)<n:
        for q in qs:
            if len(chosen)>=n:break
            if q:chosen.append(q.popleft())
        qs=[q for q in qs if q]
    return chosen

def example(r,increment):
    live=live_score(r)
    return {k:r.get(k) for k in ("id","name","family","category","subtype","qid","base","mh_bonus","memorial_bonus_filtered","languages_stored","excluded_editions","languages_filtered_historical","languages_live_filtered","wiki_bonus_filtered","nature_bonus","total_filtered","photo","paris_8km","frwiki")} | {
        "additional_base":increment,"score_with_increment":round(r["total_filtered"]+increment,3),
        "live_filtered_score":live,"live_crosscheck":live is not None and round(live+increment,3)>=4.25}

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--diagnostic",type=pathlib.Path,required=True)
    a.add_argument("--output",type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    d=json.loads((args.diagnostic/"summary.json").read_text())
    rows=json.loads((args.diagnostic/"rows.json").read_text())
    if d["candidate_digest"]!=CANDIDATE or d["api_failures"] or d["scope_rows"]!=len(rows):raise ValueError("Incomplete or unexpected diagnostic")
    if len({r["id"] for r in rows})!=len(rows):raise ValueError("Duplicate diagnostic rows")
    byid={r["id"]:r for r in rows}
    if not set(WITNESSES)<=set(byid):raise ValueError("Missing witnesses")
    if set(d["language_excluded"])!={"cebwiki","warwiki"}:raise ValueError("Wrong language exclusions")
    witnesses={}
    for i,name in WITNESSES.items():
        r=byid[i];inc=.5 if r["category"]=="col" and mutable(r) else 0
        score=r["total_filtered"];live=live_score(r)
        witnesses[name]={"id":i,"languages_stored":r["languages_stored"],"excluded_editions":r["excluded_editions"],"languages_filtered_historical":r["languages_filtered_historical"],"languages_live_filtered":r["languages_live_filtered"],"raw_score":r["total_raw"],"filtered_score":score,"live_filtered_score":live,"col_bonus_preview":inc,"preview_score":round(score+inc,3) if score is not None else None,"preview_pass":round(score+inc,3)>=4.25 if score is not None else None,"live_preview_pass":round(live+inc,3)>=4.25 if live is not None else None}
    panels={};summary={}
    categories=sorted({r["category"] for r in rows if r["category"] and mutable(r)})
    for c in categories:
        group=[r for r in rows if r["category"]==c and mutable(r)]
        for inc in (.25,.5):
            promoted=[r for r in group if would_promote(r,inc)]
            if not promoted:continue
            k=f"{c}:+{inc:.2f}"
            selected=select_examples(promoted)
            panels[k]=[example(r,inc) for r in selected]
            summary[k]={"count":len(promoted),"examples":len(selected),"photo_reference":sum(r["photo"] for r in promoted),"paris_8km":sum(r["paris_8km"] for r in promoted),"live_score_also_passes":sum(live_score(r) is not None and round(live_score(r)+inc,3)>=4.25 for r in promoted),"families":dict(collections.Counter(r["family"] for r in promoted))}
    cols=[r for r in rows if r["category"]=="col" and would_promote(r,.5)]
    report={"diagnostic_candidate_digest":CANDIDATE,"threshold":4.25,"language_excluded":d["language_excluded"],"witnesses":witnesses,"col_preview":{"increment":.5,"additions_in_audited_reservoir":len(cols),"with_photo_reference":sum(r["photo"] for r in cols),"paris_8km":sum(r["paris_8km"] for r in cols),"both_language_counts_pass":sum(live_score(r) is not None and round(live_score(r)+.5,3)>=4.25 for r in cols)},"category_scenarios":summary,"publication":False,"limits":["Review panels, not approved promotions or a new candidate map.","+0.25/+0.50 scenarios are independent, never cumulative.","Scope is the previously audited raw score >=3.75 reservoir. No counts for unidentified languages or inaccessible evidence.","Historical filtered count is an estimate based on observed excluded editions; current exact Wikipedia count is a separate cross-check.","Examples alternate score bands and Paris/non-Paris; they are illustrative, not a population-weighted sample.","Photo presence does not affect selection or rarity. No photo rights or identity approval.","No automatic demotion of current exceptionals, castles or summits. No new base is approved by this workflow."]}
    (args.output/"summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (args.output/"panels.json").write_text(json.dumps(panels,ensure_ascii=False,indent=2))
    (args.output/"cols-preview.json").write_text(json.dumps([example(r,.5) for r in sorted(cols,key=lambda r:(-r["total_filtered"],r["id"]))],ensure_ascii=False,indent=2))
    lines=["# Rareté CIMES — revue des promotions potentielles","","Simulation uniquement : aucune modification de rareté.",""]
    for k,items in panels.items():
        lines.extend([f"## {k} — {summary[k]['count']} candidats, {len(items)} exemples","","| Lieu | Famille | Langues retenues (hist.) | Score actuel | Score simulé | Contrôle langues actuel | Photo |","|---|---|---:|---:|---:|---|---|"])
        for r in items:
            name=str(r["name"]).replace("|","/")
            lines.append(f"| {name} | {r['family']} | {r['languages_filtered_historical']} | {r['total_filtered']:.3f} | {r['score_with_increment']:.3f} | {'OK' if r['live_crosscheck'] else 'À revoir'} | {'Oui' if r['photo'] else 'Non'} |")
        lines.append("")
    (args.output/"panels.md").write_text("\n".join(lines),encoding="utf-8")
    print("RARITY_REVIEW_PANELS",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
