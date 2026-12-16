"""Consolidate previously downloaded audits; zero network requests.
Review queues are not publication authorizations."""
import argparse,collections,json,pathlib,re,html
p=argparse.ArgumentParser()
p.add_argument("--inputs",required=True,type=pathlib.Path)
p.add_argument("--rarity",required=True,type=pathlib.Path)
p.add_argument("--output",required=True,type=pathlib.Path)
a=p.parse_args()
rarity={k:v for f in a.rarity.glob("*.json") for k,v in json.loads(f.read_text()).items()}
assert len(rarity)==181727, "Unexpected rarity registry"
places={}
def norm(s):return str(s or "").replace("_"," ").strip().casefold()
def key(c):return norm(c.get("file"))
def rank(c):
    return (c.get("visual_feedback")!="preferred",c.get("visual_feedback")!="accepted",c.get("quality")!="priority_review",-len(c.get("sources",[])), -min(c.get("width") or 0,c.get("height") or 0),key(c))
for f in sorted(a.inputs.rglob("*.json")):
    if f.name not in ("photo-audit.json","deep.json","baseline.json"):continue
    report=json.loads(f.read_text())
    for r in report["results"]:
        k=str(r["id"])
        row=places.setdefault(k,{**{x:r.get(x) for x in ("id","name","type","region","existing","lat","lon")},"rarity":rarity.get(k),"candidates":{},"blocked":set(),"audits":[]})
        row["audits"].append(str(f.relative_to(a.inputs)))
        for c in r["candidates"]:
            name=key(c)
            if not name:continue
            if c.get("identity_hold") or c.get("visual_feedback")=="rejected" or c.get("identity_assessment")=="wrong_subject" or c.get("quality")=="reject":
                row["blocked"].add(name);continue
            if c.get("quality") not in ("priority_review","review") and c.get("visual_feedback") not in ("preferred","accepted"):continue
            if not c.get("artist") or not c.get("page") or not c.get("thumb"):continue
            if not re.fullmatch(r"CC BY(?:-SA)? (?:1\.0|2\.0|2\.5|3\.0|4\.0)|CC0(?: 1\.0)?|Public domain|Domaine public",c.get("lic",""),re.I):continue
            old=row["candidates"].get(name)
            if old is None or rank(c)<rank(old):row["candidates"][name]=c
rows=[]
for row in places.values():
    cs=sorted((c for k,c in row.pop("candidates").items() if k not in row["blocked"]),key=rank)
    row["blocked"]=sorted(row["blocked"])
    if cs:rows.append({**row,"candidates":cs[:5],"candidate_count":len(cs),"status":"review_required"})
rows.sort(key=lambda r:(-(r["rarity"] if isinstance(r["rarity"],int) else -1),bool(r["existing"]),rank(r["candidates"][0]),r["id"]))
a.output.mkdir(parents=True,exist_ok=True)
(a.output/"review-queue.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2))
counts=collections.Counter()
for r in rows:counts[(str(r["rarity"]), "replacement" if r["existing"] else "missing")]+=1
summary={"unique_audited":len(places),"reviewable":len(rows),"by_rarity_and_status":{":".join(k):v for k,v in counts.items()},"approved":0,"network_requests":0}
(a.output/"summary.json").write_text(json.dumps(summary,indent=2))
def esc(s):return html.escape(str(s or ""),quote=True)
for tier in (2,1,0,None):
    subset=[r for r in rows if r["rarity"]==tier]
    for offset in range(0,len(subset),30):
        batch=subset[offset:offset+30]
        parts=['<!doctype html><meta charset="utf-8"><title>CIMES - Revue photo</title><style>body{font:15px system-ui;margin:24px;color:#173d30}section{border-bottom:1px solid #ccc;padding:12px 0}.grid{display:flex;flex-wrap:wrap;gap:12px}article{width:230px}img{width:230px;height:155px;object-fit:contain;background:#eee}small{display:block;overflow-wrap:anywhere}</style><h1>CIMES — Sélection photo</h1><p>Candidats uniquement. Vérifier sujet, rendu et droits avant intégration.</p>']
        for r in batch:
            parts.append('<section><h2>'+esc(r["name"])+'</h2><small>'+esc(r["id"])+' | '+esc(r["region"])+'</small><div class="grid">')
            for i,c in enumerate(r["candidates"],1):
                parts.append('<article><a href="'+esc(c["page"])+'"><img loading="lazy" src="'+esc(c["thumb"])+'"></a><b>'+str(i)+'. '+esc(c["file"])+'</b><small>'+esc(c["lic"])+' | '+esc(c["artist"])+'</small><small>'+esc(c["quality"])+'</small></article>')
            parts.append('</div></section>')
        (a.output/f"rarity-{tier}-batch-{offset//30+1:02}.html").write_text("".join(parts))
print(json.dumps(summary,ensure_ascii=False))
