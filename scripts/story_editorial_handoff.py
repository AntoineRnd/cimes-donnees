"""Editorial handoff: reuse qualified sources, not more grammar filters.
Preserve existing histories and all factual drafts. Provide source references,
producer/licence/date and a small read-only editorial panel; no copied prose
in the delivery, no publication, no catalogue or rarity changes.
"""
import argparse,collections,json,pathlib,re,hashlib
from photo_priority_audit import read
from story_merimee_enrichment import REGISTRY
from story_datatourisme_drafts import fetch,PIN
import story_datatourisme_enrichment as dt
def load(path,name):
    return read(path/(name+".json"))
def main():
    a=argparse.ArgumentParser()
    for x in ("consolidated","revalidated","history","output","csv"):a.add_argument("--"+x,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    for p in (args.consolidated,args.revalidated,args.history):
        if load(p,"summary")["registry_sha256"]!=REGISTRY:raise ValueError("Wrong registry")
    manifest=load(args.consolidated,"source-manifest")
    if len(manifest)!=1143 or len({r["id"] for r in manifest})!=1143:raise ValueError("Wrong source inventory")
    byid={r["id"]:r for r in manifest}
    drafts=load(args.consolidated,"merimee-factual-drafts")+load(args.history,"historical-drafts")
    if len(drafts)!=136 or len({r["id"] for r in drafts})!=136 or not {r["id"] for r in drafts}<=set(byid):raise ValueError("Wrong factual drafts")
    drafted={r["id"] for r in drafts}
    tourism=load(args.revalidated,"datatourisme-revalidated")
    if len(tourism)!=524 or len({r["id"] for r in tourism})!=524 or not {r["id"] for r in tourism}<=set(byid):raise ValueError("Wrong tourism sources")
    history=[r for r in tourism if r["historical_cue"] and r["id"] not in drafted]
    if len(history)!=162:raise ValueError("Wrong editorial queue")
    history.sort(key=lambda r:(r["rarity"]!="remarquable",r["name"],r["id"]))
    # The previously identified historical cues are a priority only, never
    # a condition that a description must match a construction-date regex.
    queue=[{**r,"category":byid[r["id"]]["category"],"review":"read_source_then_write_short_original_summary"} for r in history]
    remaining=[r for r in tourism if not r["historical_cue"] and r["id"] not in drafted]
    wiki=[{"id":r["id"],"name":r["name"],"rarity":r["rarity"],"category":r["category"],
           "qid":r["evidence"]["qid"],"source_url":"https://www.wikidata.org/wiki/"+r["evidence"]["qid"],
           "review":"use_existing_wikipedia_article_if_relevant"}
          for r in manifest if r["source_group"]=="existing" and r["evidence"].get("frwiki") and re.fullmatch(r"Q\d+",str(r["evidence"].get("qid")))]
    # Select a limited panel for actual editorial reading; no raw prose
    # exported to the delivery. Record the pinned CSV row and its hash so
    # the exact source may be recovered without a fuzzy name search.
    panel=queue[:12]
    targets={r["sourceId"]:r for r in panel}
    if len(targets)!=len(panel):raise ValueError("Duplicate editorial URI")
    fetch(args.csv)
    found={}
    for row_number,r in enumerate(dt.rows(args.csv),start=2):
        u=dt.uri(r["sourceId"])
        if u not in targets:continue
        p=targets[u]
        if hashlib.sha256(r["description"].encode()).hexdigest()!=p["description_sha256"]:continue
        if not dt.valid(r):continue
        found[u]={"id":p["id"],"name":p["name"],"rarity":p["rarity"],"sourceId":u,"producer":p["producer"],"updated":p["updated"],
                  "license":"Licence Ouverte 2.0","dataset":dt.DATASET,"csv_record_number":row_number,"source_sha256":PIN,
                  "description_sha256":p["description_sha256"],"description_chars":len(r["description"])}
    if len(found)!=len(targets):raise ValueError("Editorial source replay incomplete")
    report={"registry_sha256":REGISTRY,"source_inventory":len(manifest),"factual_drafts_preserved":len(drafts),
            "tourism_historical_priority":len(queue),"tourism_other_descriptions_for_review":len(remaining),
            "known_french_wikipedia_leads":len(wiki),"editorial_panel_source_records_verified":len(found),
            "approved_texts":0,"note":"Editorial handoff only. Historical cues are not a publication approval. Use short original text if useful, existing sources otherwise, and no mandatory history for natural sites."}
    for name,obj in (("summary",report),("factual-drafts",drafts),("tourism-priority",queue),("tourism-other",remaining),("wikipedia-existing",wiki),("editorial-panel",list(found.values()))):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print("STORY_EDITORIAL_HANDOFF",json.dumps(report,ensure_ascii=False),flush=True)
    print("STORY_EDITORIAL_PANEL",json.dumps(list(found.values()),ensure_ascii=False),flush=True)
if __name__=="__main__":main()
