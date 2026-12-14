"""Revalidate already known DATAtourisme source IDs and extract conservative
original historical drafts. The pinned source prose is never exported.
No app, CW5, catalogue, or rarity changes.
"""
import argparse,collections,datetime,hashlib,json,pathlib,re,urllib.request
from photo_priority_audit import read,load_registry,catalogue,canonicalize
import story_datatourisme_enrichment as dt
from story_merimee_enrichment import REGISTRY,norm,point,distance
SOURCE="https://static.data.gouv.fr/resources/datatourisme-la-plateforme-nationale-des-donnees-touristiques/cf247ad9-5bcd-4c8a-8f4d-f49f0803bca1/20261214-034854/datatourisme-place.csv"
PIN="2357d4fd5c5ca399f6af1be913d8ad2d854314fc8993ccbd0b6b9e78df3e8a95"
# A named building followed immediately by the dated event is required.
# No dates inferred from visits, restoration, opening hours or nearby monuments.
EVENT=re.compile(r"^\s*(?P<subject>[^.!?;:\n]{5,130}?)\s+(?P<verb>fut construit[e]?|a été construit[e]?|fut édifié[e]?|a été édifié[e]?|fut bâti[e]?|a été bâti[e]?)\s+en\s+(?P<year>1\d{3}|20[0-2]\d)\b",re.I)
def factual_draft(name,text):
    m=EVENT.match(text)
    if not m:return None
    subject=norm(m["subject"])
    if subject not in {norm(name),"le "+norm(name),"la "+norm(name),"l "+norm(name),"les "+norm(name)}:return None
    year=int(m["year"])
    if year>datetime.date.today().year:return None
    return {"text":"D’après la notice de l’office de tourisme, la construction de ce lieu date de "+str(year)+".","construction_year":year}
def fetch(path):
    req=urllib.request.Request(SOURCE,headers={"User-Agent":"CIMES-heritage-source-audit/1.0"})
    sha=hashlib.sha256();size=0
    with urllib.request.urlopen(req,timeout=120) as f,path.open("wb") as target:
        while chunk:=f.read(1024*1024):
            size+=len(chunk)
            if size>600_000_000:raise ValueError("Source exceeds pinned size budget")
            sha.update(chunk);target.write(chunk)
    if sha.hexdigest()!=PIN:raise ValueError("Source digest mismatch")
def main():
    a=argparse.ArgumentParser()
    for x in ("atlas-root","consolidated","output","csv"):a.add_argument("--"+x,type=pathlib.Path,required=True)
    args=a.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    summary=read(args.consolidated/"summary.json")
    if summary["registry_sha256"]!=REGISTRY or summary["source_manifest_count"]!=1143 or summary["merimee_drafts"]!=134:raise ValueError("Wrong baseline")
    manifest=read(args.consolidated/"source-manifest.json")
    if len(manifest)!=1143 or len({r["id"] for r in manifest})!=1143:raise ValueError("Wrong manifest")
    _,aliases,overrides,_=load_registry(args.atlas_root)
    raw,regions,conflicts=catalogue(args.atlas_root/"enrichi")
    if conflicts:raise ValueError("Catalogue conflicts")
    places={i:p for i,p,_,_ in canonicalize(raw,regions,aliases,overrides,True)}
    sources=dt.existing_sources()
    owners=collections.defaultdict(set)
    for i,u in sources.items():owners[u].add(aliases.get(i,i))
    target={}
    for m in manifest:
        i=m["id"];e=m["evidence"]
        if m["source_group"]=="datatourisme":uris={dt.uri(e["sourceId"])}
        elif m["source_group"]=="existing":uris={sources.get(x) for x in e.get("datatourisme_ids",[])}
        else:continue
        uris.discard(None)
        if len(uris)==1:
            u=next(iter(uris))
            if owners[u]-{i}:continue
            target[i]=(u,m);owners[u].add(i)
    reverse={u:i for i,(u,_) in target.items() if len(owners[u])==1}
    fetch(args.csv)
    out={};invalid=set();counts=collections.Counter()
    for r in dt.rows(args.csv):
        counts["rows"]+=1
        u=dt.uri(r["sourceId"])
        if u not in reverse:continue
        i=reverse[u];m=target[i][1];p=places[i]
        if not dt.valid(r) or not dt.category(p,r) or not point(r["lat"],r["lon"]):invalid.add(i);continue
        d=distance(point(r["lat"],r["lon"]),point(p["lat"],p["lon"]))
        if d>100 or not (dt.variants(p["n"])&dt.variants(r["name"])):invalid.add(i);continue
        if m["source_group"]=="datatourisme" and hashlib.sha256(r["description"].encode()).hexdigest()!=m["evidence"]["description_sha256"]:invalid.add(i);continue
        historical=bool(re.search(r"\b(?:siècle|construit|construite|édifié|édifiée|classé|inscrit|fondé|fondée|historique|ancienne|ancien)\b",r["description"],re.I))
        record={"id":i,"name":m["name"],"rarity":m["rarity"],"source":"DATAtourisme","producer":r["producer"],
                "sourceId":u,"updated":r["updated"][:10],"license":"Licence Ouverte 2.0","distance_m":round(d,1),
                "historical_cue":historical,"description_chars":len(r["description"]),"description_sha256":hashlib.sha256(r["description"].encode()).hexdigest(),
                "draft":factual_draft(m["name"],r["description"]),"status":"candidate_not_published"}
        if i in out and out[i]!=record:invalid.add(i)
        out[i]=record
    if counts["rows"]!=646233:raise ValueError("Wrong pinned national row count")
    for i in invalid:out.pop(i,None)
    report={"registry_sha256":REGISTRY,"source_sha256":PIN,"baseline_sources":1143,"baseline_merimee_drafts":134,"target_ids":len(target),
            "revalidated":len(out),"historical_cues":sum(r["historical_cue"] for r in out.values()),
            "new_factual_drafts":sum(bool(r["draft"]) for r in out.values()),"revalidated_by_rarity":dict(collections.Counter(r["rarity"] for r in out.values())),
            "rejected_or_absent":len(target)-len(out),"approved_texts":0,
            "note":"Historical cue is not verified history. Only explicit named-subject construction years create original drafts. No copied source prose, no publication."}
    for name,obj in (("summary",report),("datatourisme-revalidated",list(out.values()))):
        (args.output/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    print("STORY_DATATOURISME_REVALIDATED",json.dumps(report,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
