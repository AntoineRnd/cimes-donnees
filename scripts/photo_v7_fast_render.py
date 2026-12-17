"""Render frozen V7 candidate selections without network commune lookups.
Reuse archived thumbnails and already resolved communes; no discovery or publication."""
import argparse,collections,csv,hashlib,io,json,os,pathlib,re,shutil,zipfile
from PIL import Image

EXPECTED={"sommet":652,"grotte":72,"fort":73,"eglise":101,"autres":854}
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def write(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(v,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
def find(z,base):
    names=[n for n in z.namelist() if pathlib.PurePosixPath(n).name==base]
    assert len(names)==1,(base,names)
    return json.loads(z.read(names[0]))
def prepare(a):
    a.out.mkdir(parents=True,exist_ok=True)
    cache=a.out/"cache";cache.mkdir(exist_ok=True)
    grouped={};ids=set();expected_pages=set()
    for group,count in EXPECTED.items():
        with zipfile.ZipFile(a.source/(group+".zip")) as z:
            candidates=find(z,"candidats.json");selected=find(z,"audit-selections.json")
        assert len(candidates)==count and len({r["id"] for r in candidates})==count
        by={r["id"]:r for r in candidates}
        for family,rows in selected.items():
            assert family not in grouped
            for i,r in enumerate(rows,1):
                assert r["numero"]==i and r["type"]==family and r["id"] not in ids
                assert r["id"] in by and str(r["candidates"][0]["pageid"])==str(by[r["id"]]["candidates"][0]["pageid"])
                ids.add(r["id"]);expected_pages.add(str(r["candidates"][0]["pageid"]))
            grouped[family]=rows
    assert len(grouped["sommet"])==651
    localities={};seeded=0
    for p in sorted(a.cache_zips.glob("*.zip")):
        with zipfile.ZipFile(p) as z:
            for n in z.namelist():
                pp=pathlib.PurePosixPath(n)
                if pp.name=="grille-controle.csv":
                    try:
                        for r in csv.DictReader(io.StringIO(z.read(n).decode("utf-8-sig")),delimiter=";"):
                            if r.get("code_insee") and r.get("commune") and r.get("id") in ids:
                                localities[r["id"]]=(r["commune"],r["code_insee"])
                    except (UnicodeError,csv.Error):continue
                elif pp.parent.name=="cache" and re.fullmatch(r"[0-9]+\.jpg",pp.name) and pp.stem in expected_pages:
                    dest=cache/pp.name
                    if dest.exists():continue
                    try:
                        raw=z.read(n)
                        with Image.open(io.BytesIO(raw)) as im:im.verify()
                        dest.write_bytes(raw);seeded+=1
                    except Exception:continue
    for family,rows in grouped.items():
        for r in rows:
            if r["id"] in localities:
                r["commune_known"],r["code_insee_known"]=localities[r["id"]]
            else:
                try:r["commune_known"]=f"GPS {float(r['lat']):.5f}, {float(r['lon']):.5f} (commune inconnue)"
                except (ValueError,TypeError):r["commune_known"]="Commune non déterminée"
                r["code_insee_known"]=""
    # Each family preserves original indices and sampling; pack small tasks together.
    packs=[];cur=[];size=0
    order=["sommet","grotte","fort","eglise"]+sorted(set(grouped)-{"sommet","grotte","fort","eglise"})
    for f in order:
        rows=grouped.get(f,[])
        for start in range(0,len(rows),100):
            batch=rows[start:start+100]
            if size+len(batch)>100 and cur:
                packs.append(cur);cur=[];size=0
            cur.append({"family":f,"lot":f"lot-{1+start//100:02d}","rows":batch})
            size+=len(batch)
    if cur:packs.append(cur)
    matrix=[]
    for i,pack in enumerate(packs,1):
        key=f"{i:02d}";n=sum(len(t["rows"]) for t in pack)
        write(a.out/"packs"/(key+".json"),pack)
        matrix.append({"pack":key,"count":n,"label":" + ".join(t["family"]+" "+str(t["rows"][0]["numero"])+"-"+str(t["rows"][-1]["numero"]) for t in pack)})
    assert sum(x["count"] for x in matrix)==len(ids)
    summary={"candidates":sum(EXPECTED.values()),"selected":len(ids),"families":{k:len(v) for k,v in grouped.items()},"seeded_thumbnails":seeded,"known_communes":len(localities),"packs":len(packs),"published":0}
    write(a.out/"summary.json",summary);write(a.out/"matrix.json",{"include":matrix})
    print("FAST_RENDER_PREPARED",json.dumps(summary,ensure_ascii=False),flush=True)
def render(a):
    from photo_families_v6 import review
    pack=read(a.source/"packs"/(a.pack+".json"))
    for task in pack:
        family,lot,rows=task["family"],task["lot"],task["rows"]
        out=a.out/family/lot;cache=out/"cache";cache.mkdir(parents=True,exist_ok=True)
        for r in rows:
            fname=str(r["candidates"][0]["pageid"])+".jpg"
            src=a.source/"cache"/fname
            if src.is_file():shutil.copyfile(src,cache/fname)
            assert r.get("commune_known"),"network municipality lookup forbidden"
        write(out/"audit-selection.json",rows)
        stats={"family":family,"first_number":rows[0]["numero"],"last_number":rows[-1]["numero"],"total_audit_unique":len(rows),"survey_size":sum(r["sondage"] for r in rows),"notable_audit_size":sum(r["rarity"]!="classique" for r in rows),"published":0,"communes_policy":"previously resolved only; GPS fallback"}
        review(family,rows,stats,out)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("prepare","render"))
    p.add_argument("--source",type=pathlib.Path,required=True)
    p.add_argument("--out",type=pathlib.Path,required=True)
    p.add_argument("--cache-zips",type=pathlib.Path)
    p.add_argument("--pack")
    a=p.parse_args()
    if a.mode=="prepare":prepare(a)
    else:render(a)
if __name__=="__main__":main()
