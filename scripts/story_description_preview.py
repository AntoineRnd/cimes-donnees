"""Build a preview of reusable open-data descriptions, with attribution.
No new identity matching, no generated facts, no app writes. Existing stories
are kept; excerpts are labelled as descriptions, never as verified history.
"""
import argparse,collections,hashlib,json,pathlib,re
from photo_priority_audit import read
from story_merimee_enrichment import REGISTRY
from story_datatourisme_drafts import fetch,PIN
import story_datatourisme_enrichment as dt
LICENSE_URL="https://www.etalab.gouv.fr/licence-ouverte-open-licence/"
RIGHTS_SOURCE="https://www.datatourisme.fr/utiliser-les-donnees/"
CUE=re.compile(r"\b(?:siècle|construit(?:e|s|es)?|édifié(?:e|s|es)?|classé(?:e|s|es)?|inscrit(?:e|s|es)?|fondé(?:e|s|es)?|historique|ancienne?|restauré(?:e|s|es)?)\b",re.I)
PRACTICAL=re.compile(r"(?:https?://|www\.|[\w.+-]+@[\w.-]+\.[a-z]{2,}|(?:\+33|0[1-9])(?:[ .-]?\d{2}){4}\b|\b(?:réservations?|tarifs?|horaires?|billetterie|ouvert tous les jours|sur rendez-vous|contactez|appelez)\b)",re.I)
def excerpt(text,history=False,max_chars=520):
    """Keep complete consecutive source sentences, without inventing facts.
    Short notices can be retained intact. Practical information is not useful
    in the history card. The source remains accessible for missing context.
    """
    text=" ".join(text.split())
    parts=[s.strip() for s in re.split(r"(?<=[.!?])\s+",text) if s.strip()]
    candidates=[]
    for i in range(len(parts)):
        for n in range(1,4):
            chunk=parts[i:i+n]
            if len(chunk)!=n or any(PRACTICAL.search(s) for s in chunk):break
            joined=" ".join(chunk)
            if len(joined)>max_chars:break
            if len(joined)<60:continue
            if not all(s.endswith((".","!","?")) for s in chunk):continue
            cue=bool(CUE.search(joined))
            if history and not cue:continue
            candidates.append((i,n,joined,cue))
    if not candidates:return None
    # Prefer the source's opening and two or three sentences, not a grammar
    # match or a required year. Never stitch non-consecutive text.
    i,n,result,cue=min(candidates,key=lambda x:(x[0],-x[1],-len(x[2])))
    return {"text":result,"excerpt":result!=text,"historical_cue":cue,"sentences":n}
def main():
    a=argparse.ArgumentParser()
    for x in ("editorial","csv","output"):a.add_argument("--"+x,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    s=read(args.editorial/"summary.json")
    if s["registry_sha256"]!=REGISTRY or s["source_inventory"]!=1143 or s["factual_drafts_preserved"]!=136:raise ValueError("Wrong baseline")
    drafts=read(args.editorial/"factual-drafts.json")
    wiki=read(args.editorial/"wikipedia-existing.json")
    priority=read(args.editorial/"tourism-priority.json")
    other=read(args.editorial/"tourism-other.json")
    if (len(drafts),len(wiki),len(priority),len(other))!=(136,275,162,360):raise ValueError("Wrong editorial counts")
    ids={r["id"] for r in drafts}
    all_rows=priority+other
    if len({r["id"] for r in all_rows})!=522 or ids&{r["id"] for r in all_rows}:raise ValueError("Overlapping drafts")
    targets={r["sourceId"]:(r,True) for r in priority}
    targets.update({r["sourceId"]:(r,False) for r in other})
    if len(targets)!=522:raise ValueError("Duplicate source URI")
    fetch(args.csv)
    found={};previews={};count=0
    for r in dt.rows(args.csv):
        count+=1
        u=dt.uri(r["sourceId"])
        if u not in targets:continue
        prior,historical=targets[u]
        h=hashlib.sha256(r["description"].encode()).hexdigest()
        if h!=prior["description_sha256"] or not dt.valid(r):continue
        if r["producer"]!=prior["producer"] or r["updated"][:10]!=prior["updated"]:raise ValueError("Changed attribution")
        if u in found and found[u]!=h:raise ValueError("Conflicting source")
        found[u]=h
        x=excerpt(r["description"],historical)
        if x:
            previews[prior["id"]]={**{k:prior[k] for k in ("id","name","rarity","sourceId","producer","updated","description_sha256")},
                **x,"kind":"historical_description_candidate" if historical else "general_description_candidate",
                "source":"DATAtourisme","license":"Licence Ouverte 2.0","license_url":LICENSE_URL,
                "rights_source":RIGHTS_SOURCE,"source_snapshot_sha256":PIN,
                "attribution":"Source : "+r["producer"]+" · DATAtourisme · "+prior["updated"],
                "adaptation":"Extrait de la description d'origine" if x["excerpt"] else "Description d'origine",
                "status":"preview_not_published","existing_story_policy":"do_not_replace"}
    if count!=646233 or set(found)!=set(targets):raise ValueError("Incomplete pinned source replay")
    report={"registry_sha256":REGISTRY,"source_sha256":PIN,"factual_drafts_preserved":136,
            "known_wikipedia_references_preserved":275,"descriptions_replayed":522,
            "historical_description_previews":sum(r["kind"]=="historical_description_candidate" for r in previews.values()),
            "general_description_previews":sum(r["kind"]=="general_description_candidate" for r in previews.values()),
            "previews_by_rarity":dict(collections.Counter(r["rarity"] for r in previews.values())),
            "without_suitable_excerpt":522-len(previews),"approved_texts":0,
            "note":"Preview of openly licensed attributed source descriptions, not original historical summaries or publication approval. General descriptions are not labelled as history. Existing stories take priority."}
    for name,obj in (("summary",report),("factual-drafts",drafts),("description-previews",list(previews.values())),("wikipedia-existing",wiki)):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print("STORY_DESCRIPTION_PREVIEW",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
