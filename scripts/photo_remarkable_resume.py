"""Resume the interrupted 720-place pilot, only for missing rows.
Search name and geography independently; stop repeated requests to a saturated
endpoint. Preserve completed rows verbatim. Reference discovery only.
"""
import argparse,collections,json,pathlib,time
from photo_reference_proposals import request,COMMONS
from photo_discovery_remaining import add,candidate
from photo_remarkable_discovery import metadata,localkey,valid_qid

def search(p,mode,files):
    if mode=="name":
        title=(p.get("name") or "").strip().replace('"',"")
        if not title:return
        d=request(COMMONS,{"action":"query","list":"search","srnamespace":6,"srsearch":'"'+title+'"',"srlimit":20,"format":"json","maxlag":5})
        for x in d.get("query",{}).get("search",[]):add(files,COMMONS,x.get("title"),"title_search")
    else:
        if p.get("lat") is None or p.get("lon") is None:return
        d=request(COMMONS,{"action":"query","list":"geosearch","gsnamespace":6,"gscoord":f'{p["lat"]}|{p["lon"]}',"gsradius":1000 if p.get("category")=="sommet" else 350,"gslimit":25,"format":"json","maxlag":5})
        for x in d.get("query",{}).get("geosearch",[]):add(files,COMMONS,x.get("title"),"nearby")
def main():
    a=argparse.ArgumentParser()
    a.add_argument("--prior",type=pathlib.Path,required=True)
    a.add_argument("--output",type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    panel=json.loads((args.prior/"panel.json").read_text())
    old=json.loads((args.prior/"candidates.json").read_text())
    prior=json.loads((args.prior/"summary.json").read_text())
    assert len(panel)==720 and 662<=len(old)<=720 and len({r["id"] for r in old})==len(old)
    assert prior["sample_size"]==720 and set(r["id"] for r in old)<=set(p["id"] for p in panel)
    rows={r["id"]:r for r in old}
    pending=[p for p in panel if p["id"] not in rows]
    assert all(not valid_qid(p) for p in pending)
    previous_partials={r["id"]:r for r in json.loads((args.prior/"partial-attempts.json").read_text())} if (args.prior/"partial-attempts.json").exists() else {}
    errors=[];partials=[];busy=collections.Counter();stopped=set()
    def save():
        result=list(rows.values())
        summary={"pool":prior["pool"],"sample_size":len(panel),"prior_preserved":len(old),"new_complete":len(rows)-len(old),"processed":len(rows),"remaining":len(panel)-len(rows),"partial_attempts":len(partials),"with_candidate":sum(bool(r["candidates"]) for r in result),"with_subject_evidence":sum(any(c["subject_evidence"]!="manual_subject_review" for c in r["candidates"]) for r in result),"total_candidates":sum(len(r["candidates"]) for r in result),"endpoint_paused":sorted(stopped),"errors":errors,"publication_approved":0}
        for name,value in (("summary",summary),("candidates",result),("partial-attempts",partials),("panel",panel)):
            (args.output/(name+".json")).write_text(json.dumps(value,ensure_ascii=False,indent=2))
        print("REMARKABLE_RESUME",json.dumps({**summary,"errors":len(errors)},ensure_ascii=False),flush=True)
    for p in pending:
        f={};failed=[]
        previous=previous_partials.get(p["id"],{})
        modes=previous.get("pending_sources",["geo","name"])
        if "metadata" in modes:modes=["geo","name"]
        for mode in ("geo","name"):
            if mode not in modes:continue
            if mode in stopped:
                failed.append(mode);continue
            try:
                search(p,mode,f);busy[mode]=0
            except (OSError,ValueError,RuntimeError) as e:
                msg=str(e)[:250];errors.append({"id":p["id"],"stage":mode,"error":msg});failed.append(mode)
                if any(x in msg.lower() for x in ("busy","429","503","maxlag")):
                    busy[mode]+=1
                    if busy[mode]>=2:stopped.add(mode)
                    else:time.sleep(30)
            time.sleep(2)
        ident={"state":"needs_identity_review"}
        before=len(errors)
        pages=metadata(list(f.values()),errors,p["id"])
        if len(errors)>before:failed.append("metadata")
        found={c["source_page"]:c for c in previous.get("candidates",[])}
        for x in f.values():
            try:
                c=candidate(p,x,pages.get((x["host"],localkey(x["file"])),{}),ident)
            except (TypeError,AttributeError,ValueError,KeyError) as e:
                errors.append({"id":p["id"],"stage":"candidate","error":str(e)[:250]});failed.append("metadata");continue
            if c:
                prior_c=found.setdefault(c["source_page"],c)
                prior_c["sources"]=sorted(set(prior_c["sources"]+c["sources"]))
        ranking={"direct_subject_review":0,"name_and_location_review":1,"manual_subject_review":2}
        r={"id":p["id"],"name":p["name"],"qid":p.get("qid"),"category":p.get("category"),"regions":p.get("regions"),"identity":ident,"candidates":sorted(found.values(),key=lambda c:(ranking[c["subject_evidence"]],c["file"]))}
        if failed:partials.append({**r,"pending_sources":sorted(set(failed))})
        else:rows[p["id"]]=r
        save()
        if len(stopped)==2:break
    for i,r in previous_partials.items():
        if i not in rows and not any(x["id"]==i for x in partials):partials.append(r)
    save()
    if len(rows)!=len(panel):raise SystemExit(2)
if __name__=="__main__":main()
