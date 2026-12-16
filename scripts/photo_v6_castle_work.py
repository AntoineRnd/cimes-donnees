"""V6 diagnostic, and a frozen exhaustive human audit of V5 remarkable castles.
Nothing is published. Preserve every exact candidate ID, even on a failed download."""
import argparse,collections,csv,hashlib,io,json,math,pathlib,re,time,urllib.error
from PIL import Image,ImageOps,ImageDraw,ImageFont
from photo_v4_castle_review import get,thumb_url,wrap,FONT,BOLD
from photo_v5_castle_full_audit import write_json,csv_rows
import photo_v6_castle_selection as v6

def read(p): return json.loads(p.read_text(encoding="utf-8-sig"))
def key(r,c): return (r["id"],str(c["pageid"]))
def labels(v5dir,ref):
    rows=read(ref)
    assert collections.Counter(r["verdict"] for r in rows)=={"correct":31,"incorrect":15,"incertain":4}
    known={(r["id"],str(r["pageid"])):r["verdict"] for r in rows}
    with (v5dir/"regression-50.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f,delimiter=";"):
            known[(r["id"],str(r["ancienne_pageid"]))]=r["ancien_verdict"]
            # Explicit replacements assessed in Claude's feedback, not inferred.
            if r["numero"] in ("16","30","33","49") and r["sort_V5"]=="remplacee":
                known[(r["id"],str(r["nouvelle_pageid"]))]=("correct" if r["numero"] in ("33","49") else "incorrect")
    return known

def metadata(args):
    v6.fixtures()
    old=read(args.v5/"coverage-progress.json")
    assert len(old)==868 and len({r["id"] for r in old})==868
    by_id={r["id"]:r for r in old}
    orig=[r for r in read(args.results/"results.json") if r["candidates"]]
    assert set(by_id)=={r["id"] for r in orig}
    meta=read(args.results/"metadata.json");members=read(args.results/"category-members.json")
    plan={r["id"]:r for r in read(args.plan)}
    known=labels(args.v5,args.labels)
    results=[];ranking_only=[];exclusions=[]
    for r in orig:
        prev=by_id[r["id"]]; best,why=v6.candidates(plan[r["id"]],r,meta,members,prev["commune"]) if prev["code_insee"] else ([],{"unresolved":1})
        ranking_only.append({**prev,"candidates":best[:1]})
        kept=[c for c in best if known.get(key(r,c)) not in ("incorrect","incertain")]
        if len(kept)!=len(best):why["prior_human_rejected_or_uncertain"]=len(best)-len(kept)
        results.append({**prev,"candidates":kept[:3],"v6_candidate_count":len(kept),"v6_rejections":why})
    result={r["id"]:r for r in results}
    by_rank={r["id"]:r for r in ranking_only}
    # Fixed labeled thumbnails: calibration, NOT an independent V6 precision audit.
    sample=read(args.labels);old_sample={r["id"]:r for r in read(args.v5/"selection.json")}
    assert len(sample)==50
    for audit in sample:
        r=old_sample[audit["id"]]; c=r["candidates"][0]
        assert str(c["pageid"])==str(audit["pageid"])
        excluded=bool(v6.BAD_TITLE.search(v6.norm(c["file"])))
        exclusions.append({**audit,"new_title_exclusion":excluded,"v6_top":result[r["id"]]["candidates"][0]["file"] if result[r["id"]]["candidates"] else ""})
    csv_rows(args.out/"title-filter-calibration.csv",exclusions)
    retained=[r for r in exclusions if not r["new_title_exclusion"]]
    def counts(rows):
        return {tier:sum(r["rarity"]==tier and bool(r["candidates"]) for r in rows) for tier in ("remarquable","classique","exceptionnelle")}
    report={"processed":len(results),"v5_candidates_by_rarity":counts(old),"v6_metadata_only_by_rarity":counts(ranking_only),"v6_after_known_bad_pairs_by_rarity":counts(results),"title_filter_calibration_retained":dict(collections.Counter(r["verdict"] for r in retained)),"title_filter_calibration_removed":dict(collections.Counter(r["verdict"] for r in exclusions if r["new_title_exclusion"])),"published":0}
    reg=[]
    for r in old:
        c=r["candidates"][0] if r["candidates"] else None
        new=result[r["id"]]["candidates"][0] if result[r["id"]]["candidates"] else None
        if True:
            reg.append({"id":r["id"],"lieu":r["name"],"commune":r["commune"],"rarete":r["rarity"],"v5_photo":c["file"] if c else "","v6_photo":new["file"] if new else "","v6_pageid":new["pageid"] if new else "","verdict_humain_v6":known.get(key(r,new),"") if new else ""})
    assert len(reg)==868
    csv_rows(args.out/"coverage-comparison.csv",reg)
    write_json(args.out/"v6-candidates.json",results);write_json(args.out/"metadata-summary.json",report)
    print("V6_METADATA",json.dumps(report),flush=True)
    for r in results:
        if r["name"] in ("Manoir de Mebzon","Le Bas Plessis"):
            print("V6_RECOVERY",r["name"],r["candidates"][0]["file"] if r["candidates"] else "NO_CANDIDATE",flush=True)

def seed_cache(v5dir,cache):
    cache.mkdir(parents=True,exist_ok=True)
    for i,r in enumerate(read(v5dir/"selection.json"),1):
        p=v5dir/"vignettes"/f"{i:02d}.jpg"
        if p.exists():
            (cache/(str(r["candidates"][0]["pageid"])+".jpg")).write_bytes(p.read_bytes())
    with (v5dir/"regression-50.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f,delimiter=";"):
            p=v5dir/"regression-vignettes"/(r["numero"]+".jpg")
            if p.exists() and r["nouvelle_pageid"]:
                (cache/(str(r["nouvelle_pageid"])+".jpg")).write_bytes(p.read_bytes())

def fetch(c,cache):
    pid=str(c["pageid"]);assert pid.isdigit()
    dest=cache/(pid+".jpg")
    if dest.exists():
        try:
            with Image.open(dest) as im:im.verify()
            return dest
        except Exception:dest.unlink()
    for attempt in range(3):
        try:
            raw=get(thumb_url(c["url"]))
            im=ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
            im.thumbnail((680,500))
            tmp=dest.with_suffix(".tmp")
            im.save(tmp,format="JPEG",quality=92);tmp.replace(dest)
            return dest
        except (TimeoutError,urllib.error.URLError) as exc:
            if isinstance(exc,urllib.error.HTTPError) or attempt==2:raise
            time.sleep(10*(attempt+1))

def ellipsize(draw,s,font,width):
    s=str(s)
    if draw.textlength(s,font=font)<=width:return s
    while s and draw.textlength(s+"…",font=font)>width:s=s[:-1]
    return s+"…"

def sheets(args):
    pool=sorted([r for r in read(args.v5/"coverage-progress.json") if r["rarity"]=="remarquable" and r["candidates"]],key=lambda r:(r["commune"].casefold(),r["name"].casefold(),r["id"]))
    assert len(pool)==387 and len({r["id"] for r in pool})==387
    cache=args.out/"cache";seed_cache(args.v5,cache)
    known=labels(args.v5,args.labels)
    rows=[];pause=False
    for i,r in enumerate(pool,1):
        c=r["candidates"][0];error="";dest=None
        if not pause:
            try:dest=fetch(c,cache)
            except Exception as e:
                error=str(e)
                if getattr(e,"code",None) in (429,503):pause=True
        else:error="Service indisponible après limitation explicite"
        rows.append({"numero":i,"id":r["id"],"lieu":r["name"],"commune":r["commune"],"pageid":c["pageid"],"fichier":c["file"],"commons":c["page"],"licence":c["licence"],"license_url":c["license_url"],"auteur":c["artist"],"largeur_px":c["width"],"hauteur_px":c["height"],"score":c["score"],"verdict_anterieur_meme_photo":known.get(key(r,c),""),"vignette":str(dest.relative_to(args.out)) if dest else "","erreur_vignette":error,"verdict":"","motif":"","commentaire":""})
        if i%10==0 or i==len(pool):
            csv_rows(args.out/"grille-387.csv",rows)
            print("HUMAN_AUDIT",i,len(pool),"images",sum(bool(r["vignette"]) for r in rows),flush=True)
    W,H=2160,3000;mx=32;gap=10;cw=(W-2*mx-4*gap)//5;ch=284
    title=ImageFont.truetype(BOLD,38);header=ImageFont.truetype(FONT,24);name=ImageFont.truetype(BOLD,23);city=ImageFont.truetype(FONT,21)
    for p in range(math.ceil(len(rows)/50)):
        im=Image.new("RGB",(W,H),"#f7f6f1");d=ImageDraw.Draw(im)
        d.text((mx,20),"CIMES — Châteaux remarquables | Revue intégrale V5",font=title,fill="#183d30")
        d.text((mx,66),f"Planche {p+1}/8 • {p*50+1}–{min((p+1)*50,len(rows))} sur 387 | verdict dans grille-387.csv",font=header,fill="#48564e")
        for j,r in enumerate(rows[p*50:(p+1)*50]):
            x=mx+(j%5)*(cw+gap);y=112+(j//5)*(ch+3)
            d.rounded_rectangle((x,y,x+cw,y+ch),radius=10,fill="#ffffff",outline="#d7ddd7")
            box=(x+6,y+6,x+cw-6,y+191);d.rectangle(box,fill="#e8e9e3")
            if r["vignette"]:
                with Image.open(args.out/r["vignette"]) as src: pic=ImageOps.contain(src,(box[2]-box[0],box[3]-box[1]))
                im.paste(pic,(box[0]+(box[2]-box[0]-pic.width)//2,box[1]+(box[3]-box[1]-pic.height)//2))
            else:d.text((x+15,y+80),"IMAGE MANQUANTE",font=city,fill="#a04436")
            lines=wrap(d,f"{r['numero']:03d} • {r['lieu']}",name,cw-16)
            for k,line in enumerate(lines[:2]):d.text((x+8,y+197+25*k),ellipsize(d,line+("…" if k==1 and len(lines)>2 else ""),name,cw-16),font=name,fill="#183d30")
            d.text((x+8,y+252),ellipsize(d,r["commune"],city,cw-16),font=city,fill="#48564e")
        im.save(args.out/f"planche-{p+1:02d}.jpg",quality=92,subsampling=0)
    report={"expected":387,"rows":len(rows),"images":sum(bool(r["vignette"]) for r in rows),"sheets":8,"published":0}
    write_json(args.out/"summary.json",report)
    print("HUMAN_AUDIT_SUMMARY",json.dumps(report),flush=True)
    (args.out/"README.txt").write_text("Audit intégral des 387 remarquables V5, meilleure photo figée par lieu, aucune substitution. Huit planches. Les vignettes individuelles sont dans cache/ et les crédits complets dans grille-387.csv. Reporter correct / incorrect / incertain; une image indisponible reste non évaluée. Les verdicts précédents sont fournis uniquement pour la même paire lieu-photo. Rien de publié.",encoding="utf-8")
    assert report["images"]==387,"Images manquantes : conserver artifact et ne pas changer les candidats"

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("metadata","sheets"))
    for name in ("v5","out","labels","results","plan"):parser.add_argument("--"+name,type=pathlib.Path,required=name in ("v5","out","labels"))
    a=parser.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    {"metadata":metadata,"sheets":sheets}[a.mode](a)
if __name__=="__main__":main()
