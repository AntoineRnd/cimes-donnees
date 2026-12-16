"""Stage the 259 Claude-validated V5 castle photos; only one rescue candidate per rejected place."""
import argparse,collections,csv,html,json,math,pathlib,re
from PIL import Image,ImageOps,ImageDraw,ImageFont
import photo_v6_castle_selection as v6
from photo_v6_castle_work import read,seed_cache,fetch,labels,ellipsize
from photo_v5_castle_full_audit import write_json,csv_rows
from photo_v4_castle_review import wrap,FONT,BOLD

def main():
    p=argparse.ArgumentParser()
    for k in ("v5","out","labels","prior-labels","approved"):p.add_argument("--"+k,type=pathlib.Path,required=True)
    p.add_argument("--dry-run",action="store_true")
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    v6.fixtures()
    source=read(a.v5/"coverage-progress.json")
    by_id={r["id"]:r for r in source if r["rarity"]=="remarquable" and r["candidates"]}
    assert len(by_id)==387
    grid=read(a.labels)
    assert len(grid)==len({r["id"] for r in grid})==387 and set(by_id)=={r["id"] for r in grid}
    assert collections.Counter(r["verdict"] for r in grid)=={"correct":259,"incorrect":73,"incertain":55}
    for l in grid:assert str(by_id[l["id"]]["candidates"][0]["pageid"])==str(l["pageid"])
    approved=read(a.approved)
    accepted={l["id"] for l in grid if l["verdict"]=="correct"}
    assert approved["approved_count"]==259 and len(approved["photos"])==259 and {r["id"] for r in approved["photos"]}==accepted
    for row in approved["photos"]:
        r=by_id[row["id"]];c=r["candidates"][0]
        for field,value in (("pageid",str(c["pageid"])),("fichier",c["file"]),("photo_url",c["url"]),("source_commons",c["page"]),("licence",c["licence"]),("license_url",c["license_url"]),("auteur_original",c["artist"]),("largeur_px",c["width"]),("hauteur_px",c["height"]),("validation","correct"),("rarete","remarquable")):
            assert row[field]==value,(row["id"],field)
    write_json(a.out/"chateaux-remarquables-validees.json",approved)
    known=labels(a.v5,a.prior_labels)
    known.update({(x["id"],str(x["pageid"])):x["verdict"] for x in grid})
    diagnostics=[];pending=[]
    for l in grid:
        if l["verdict"]=="correct":continue
        row=by_id[l["id"]]
        c=row["candidates"][1] if len(row["candidates"])>=2 else None
        if not c:reason="sans_deuxieme_candidat"
        elif str(c["pageid"])==str(l["pageid"]):reason="meme_photo"
        elif v6.BAD_TITLE.search(v6.norm(c["file"])):reason="exclusion_titre"
        elif known.get((row["id"],str(c["pageid"]))) in ("incorrect","incertain"):reason="deja_ecarte_par_audit"
        else:reason="a_controler"
        diagnostics.append({"numero_v5":l["numero"],"id":row["id"],"lieu":row["name"],"commune":row["commune"],"ancien_verdict":l["verdict"],"ancienne_photo":row["candidates"][0]["file"],"second_pageid":c["pageid"] if c else "","seconde_photo":c["file"] if c else "","etat":reason})
        if reason=="a_controler":pending.append((l,row,c))
    csv_rows(a.out/"bilan-128.csv",diagnostics)
    assert len(diagnostics)==128
    print("CASTLE_RESCUE_PLAN",json.dumps(dict(collections.Counter(r["etat"] for r in diagnostics))),flush=True)
    if a.dry_run:return
    cache=a.out/"cache";seed_cache(a.v5,cache)
    rows=[];pause=False
    for i,(l,r,c) in enumerate(pending,1):
        err="";dest=None
        if not pause:
            try:dest=fetch(c,cache)
            except Exception as e:
                err=str(e)
                if getattr(e,"code",None) in (429,503):pause=True
        else:err="Service limité : téléchargement suspendu"
        rows.append({"numero":i,"numero_v5":l["numero"],"id":r["id"],"lieu":r["name"],"commune":r["commune"],"pageid":str(c["pageid"]),"fichier":c["file"],"commons":c["page"],"licence":c["licence"],"license_url":c["license_url"],"auteur":html.unescape(re.sub("<[^>]+>","",c["artist"])),"largeur_px":c["width"],"hauteur_px":c["height"],"score":c["score"],"ancien_verdict":l["verdict"],"ancien_motif":l["motif"],"vignette":str(dest.relative_to(a.out)) if dest else "","erreur_vignette":err,"verdict":"","motif":"","commentaire":""})
        if i%10==0 or i==len(pending):
            csv_rows(a.out/"grille-rattrapage.csv",rows)
            print("RATTRAPAGE",i,len(pending),"images",sum(bool(r["vignette"]) for r in rows),flush=True)
    pages=math.ceil(len(rows)/50)
    W,H=2160,3000;mx=32;gap=10;cw=(W-2*mx-4*gap)//5;ch=284
    title=ImageFont.truetype(BOLD,38);header=ImageFont.truetype(FONT,24);name=ImageFont.truetype(BOLD,23);city=ImageFont.truetype(FONT,21)
    for pidx in range(pages):
        im=Image.new("RGB",(W,H),"#f7f6f1");d=ImageDraw.Draw(im)
        d.text((mx,20),"CIMES — Châteaux remarquables | Dernier rattrapage",font=title,fill="#183d30")
        d.text((mx,66),f"Planche {pidx+1}/{pages} • {pidx*50+1}–{min((pidx+1)*50,len(rows))} sur {len(rows)} | deuxième candidat uniquement",font=header,fill="#48564e")
        for j,r in enumerate(rows[pidx*50:(pidx+1)*50]):
            x=mx+(j%5)*(cw+gap);y=112+(j//5)*(ch+3)
            d.rounded_rectangle((x,y,x+cw,y+ch),radius=10,fill="#ffffff",outline="#d7ddd7")
            box=(x+6,y+6,x+cw-6,y+191);d.rectangle(box,fill="#e8e9e3")
            if r["vignette"]:
                with Image.open(a.out/r["vignette"]) as src: pic=ImageOps.contain(src,(box[2]-box[0],box[3]-box[1]))
                im.paste(pic,(box[0]+(box[2]-box[0]-pic.width)//2,box[1]+(box[3]-box[1]-pic.height)//2))
            else:d.text((x+15,y+80),"IMAGE MANQUANTE",font=city,fill="#a04436")
            lines=wrap(d,f"{r['numero']:03d} • {r['lieu']}",name,cw-16)
            for k,line in enumerate(lines[:2]):d.text((x+8,y+197+25*k),ellipsize(d,line+("…" if k==1 and len(lines)>2 else ""),name,cw-16),font=name,fill="#183d30")
            d.text((x+8,y+252),ellipsize(d,r["commune"],city,cw-16),font=city,fill="#48564e")
        im.save(a.out/f"planche-rattrapage-{pidx+1:02d}.jpg",quality=92,subsampling=0)
    report={"approved_first_audit":259,"remaining_first_audit":128,"second_candidate_exists":sum(bool(r["second_pageid"]) for r in diagnostics),"decisions":dict(collections.Counter(r["etat"] for r in diagnostics)),"rescue_candidates":len(rows),"images":sum(bool(r["vignette"]) for r in rows),"sheets":pages,"approved_for_integration":259,"published":0}
    write_json(a.out/"summary.json",report)
    (a.out/"README.txt").write_text("Dernière passe châteaux : 259 photos validées, conservées sans retouche. Chaque lieu non validé reçoit au plus son deuxième candidat V5 s’il existe et franchit les exclusions de titres. Aucun troisième candidat, aucune substitution en cas d’erreur. Remplir grille-rattrapage.csv par correct / incorrect / incertain. Les décisions des 128 sont dans bilan-128.csv. Les 259 photos prêtes à intégrer sont dans chateaux-remarquables-validees.json ; aucune publication ni modification des raretés.",encoding="utf-8")
    print("CASTLE_FINAL_SUMMARY",json.dumps(report),flush=True)
    assert report["images"]==report["rescue_candidates"],"Incomplete thumbnails, retain exact sample"
if __name__=="__main__":main()
