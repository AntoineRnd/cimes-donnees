"""Broader but grounded historical fact extraction from revalidated tourism
notices. No source prose copied, no new identity matches or publication.
"""
import argparse,collections,datetime,hashlib,json,pathlib,re
from photo_priority_audit import read
from story_merimee_enrichment import REGISTRY,norm,period
from story_datatourisme_drafts import fetch,PIN
import story_datatourisme_enrichment as dt
SUBJECTS={"eglise":{"eglise","cet edifice","ce monument","l edifice"},"chapelle":{"chapelle","cet edifice"},"chateau":{"chateau","cet edifice"},"fort":{"fort","cet edifice"},"moulin":{"moulin","cet edifice"},"pont":{"pont","cet ouvrage"},"fontaine":{"fontaine"},"lavoir":{"lavoir"},"manoir":{"manoir","cet edifice"},"phare":{"phare"},"tour":{"tour"},"musee":{"musee"},"monument":{"monument","cet edifice"},"hotel_particulier":{"hotel particulier","cet edifice"}}
# Each expression must identify the subject and historical event in one clause.
EVENTS={"construction":r"(?:fut |a été |est |était )?(?:construit|construite|édifié|édifiée|bâti|bâtie)",
        "reconstruction":r"(?:fut |a été |est |était )?(?:reconstruit|reconstruite|rebâti|rebâtie)",
        "restauration":r"(?:fut |a été |est |était )?(?:restauré|restaurée)",
        "fondation":r"(?:fut |a été |est |était )?(?:fondé|fondée)",
        "datation":r"(?:date|datant|daté|datée)",
        "protection":r"(?:fut |a été |est )?(?:classé|classée|inscrit|inscrite)(?: au titre des monuments historiques| monument historique| aux monuments historiques)"}
DATE=r"(?P<date>(?:1\d{3}|20[0-2]\d|[IVXLCDM]+(?:e|er|ème)?\s+siècle|[0-9]{1,2}(?:e|er|ème)\s+siècle))"
CLAUSE=re.compile(r"^(?P<subject>[^,;:.!?]{3,110}?)\s*,?\s*(?P<event>"+ "|".join("(?:"+x+")" for x in EVENTS.values())+r")\s+(?:en|au|du|de)\s+"+DATE+r"(?=$|[\s,.;!?])",re.I)
def subject_keys(name,category):
    labels={norm(name)}|SUBJECTS.get(category,set())
    return labels|{a+" "+n for n in labels for a in ("le","la","l","les","ce","cette")}
def extract(name,category,text):
    facts={}
    keys=subject_keys(name,category)
    # Restrict generic subject matching to the first clause only, where the
    # already matched notice provides the referent; subsequent clauses need
    # the explicit catalogue name. No subordinate dates or adjacent sites.
    sentences=re.split(r"(?<=[.!?])\s+|\n+",text.strip())[:4]
    for j,s in enumerate(sentences):
        m=CLAUSE.match(s.strip())
        if not m:continue
        subject=norm(m["subject"])
        if subject not in (keys if j==0 else subject_keys(name,"")):continue
        tail=s[m.end():]
        if re.match(r"\s*(?:ou\b|et\b|à\b|[-–—/]|vers\b)",tail,re.I):continue
        if re.search(r"\b(?:aurait|probablement|peut-être|semble|environ|vers)\b",s[:m.end()],re.I):continue
        event=next((k for k,v in EVENTS.items() if re.fullmatch(v,m["event"],re.I)),None)
        date=m["date"]
        if date.isdigit():
            value=int(date)
            if value>datetime.date.today().year:continue
            label="en "+date
        else:
            value=period(date)
            if not value:continue
            label="au "+value
        if event=="protection":
            # Keep original distinction between listing and classification.
            event="classement" if "class" in norm(m["event"]) else "inscription"
        if event:
            facts.setdefault(event,set()).add(label)
    safe={k:next(iter(v)) for k,v in facts.items() if len(v)==1}
    templates={"construction":"Sa construction est documentée {date}.","reconstruction":"Une reconstruction est signalée {date}.",
               "restauration":"Une restauration est mentionnée {date}.","fondation":"Sa fondation est située {date}.",
               "datation":"La notice situe ce lieu {date}.","classement":"Une mesure de classement au titre des monuments historiques est mentionnée {date}.",
               "inscription":"Une mesure d’inscription au titre des monuments historiques est mentionnée {date}."}
    return {"text":" ".join(templates[k].format(date=v) for k,v in safe.items()),"facts":safe} if safe else None
def main():
    a=argparse.ArgumentParser()
    for x in ("revalidated","output","csv"):a.add_argument("--"+x,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    s=read(args.revalidated/"summary.json")
    if s["registry_sha256"]!=REGISTRY or s["source_sha256"]!=PIN or s["revalidated"]!=524:raise ValueError("Wrong baseline")
    records=read(args.revalidated/"datatourisme-revalidated.json")
    if len(records)!=524 or len({r["id"] for r in records})!=524 or len({r["sourceId"] for r in records})!=524:raise ValueError("Wrong revalidated inventory")
    # Use verified category only when available; named-subject clauses work
    # for all records. Derive a narrow category prefix from the exact name.
    def category(r):
        n=norm(r["name"])
        return next((k for k in sorted(SUBJECTS,key=len,reverse=True) if n==k or n.startswith(k+" ")),"")
    targets={r["sourceId"]:r for r in records if r["historical_cue"]}
    if len(targets)!=164:raise ValueError("Wrong history cue count")
    fetch(args.csv)
    found={};drafts={};counts=collections.Counter()
    for r in dt.rows(args.csv):
        counts["rows"]+=1
        u=dt.uri(r["sourceId"])
        if u not in targets:continue
        prior=targets[u]
        if hashlib.sha256(r["description"].encode()).hexdigest()!=prior["description_sha256"]:continue
        if not dt.valid(r):continue
        if u in found and found[u]!=r["description"]:raise ValueError("Conflicting source")
        found[u]=r["description"]
        d=extract(prior["name"],category(prior),r["description"])
        if d:drafts[prior["id"]]={**{k:prior[k] for k in ("id","name","rarity","source","producer","sourceId","updated","license","description_sha256")},**d,"status":"factual_draft_not_published"}
    if counts["rows"]!=646233 or len(found)!=164:raise ValueError("Incomplete pinned source replay")
    report={"registry_sha256":REGISTRY,"source_sha256":PIN,"historical_notices_reviewed":164,"new_factual_drafts":len(drafts),
            "drafts_by_rarity":dict(collections.Counter(r["rarity"] for r in drafts.values())),
            "fact_types":dict(collections.Counter(k for r in drafts.values() for k in r["facts"])),
            "remaining_for_editorial_review":164-len(drafts),"approved_texts":0,
            "note":"Original short factual drafts, not automatically published. Ambiguous clauses and uncertain dates excluded. No catalogue or rarity changes."}
    for name,obj in (("summary",report),("historical-drafts",list(drafts.values()))):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print("STORY_DATATOURISME_HISTORY",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
