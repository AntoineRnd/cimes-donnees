"""V5 full coverage over frozen 868 V4 candidate places and independent audit.
No selection based on old visual verdicts; they are used only for regression reporting.
"""
import argparse,collections,csv,io,json,pathlib,random,time,urllib.error
from PIL import Image,ImageOps,ImageDraw,ImageFont
from photo_v4_castle_review import commune,get,thumb_url,wrap,FONT,BOLD
from photo_v5_castle_selection import candidates,fixtures,OLD_SEED,NEW_SEED

def write_json(path,obj):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2))
    tmp.replace(path)

def csv_rows(path,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter=";")
        writer.writeheader();writer.writerows(rows)

def regression_report(out,reference,original,processed):
    by_id={r["id"]:r for r in processed}
    rows=[];pics={}
    for ref in reference:
        key=ref["id"];before=original[key]["candidates"][0]
        if key not in by_id:continue
        row=by_id[key];after=row["candidates"][0] if row["candidates"] else None
        status=("conservee" if str(after["pageid"])==ref["pageid"] else "remplacee") if after else "retiree"
        rows.append({"numero":ref["numero"],"id":key,"lieu":row["name"],"commune":row["commune"],"rarete":row["rarity"],"ancien_verdict":ref["verdict"],"ancienne_photo":before["file"],"ancienne_pageid":before["pageid"],"ancien_commons":before["page"],"sort_V5":status,"nouvelle_photo":after["file"] if after else "", "nouvelle_pageid":after["pageid"] if after else "", "nouveau_commons":after["page"] if after else "", "licence":after["licence"] if after else "", "license_url":after["license_url"] if after else "", "auteur":after["artist"] if after else "", "largeur_px":after["width"] if after else "", "hauteur_px":after["height"] if after else "", "taille_octets":after.get("size") if after else "", "source_principale":("categorie exacte" if after.get("exact_category") else "distance + identite typee") if after else "", "nouveau_verdict":ref["verdict"] if status=="conservee" else "", "motif":"","erreur_vignette":""})
        if after and status=="remplacee":
            try:
                raw=get(thumb_url(after["url"]))
                im=ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
                im.thumbnail((680,440))
                pics[ref["numero"]]=im
                (out/"regression-vignettes").mkdir(exist_ok=True)
                im.save(out/"regression-vignettes"/(ref["numero"]+".jpg"),quality=90)
            except Exception as e:
                rows[-1]["erreur_vignette"]=str(e)
    assert len(rows)==50
    csv_rows(out/"regression-50.csv",rows)
    summary={}
    for verdict in ("correct","incorrect","incertain"):
        subset=[r for r in rows if r["ancien_verdict"]==verdict]
        summary[verdict]={k:sum(r["sort_V5"]==k for r in subset) for k in ("conservee","remplacee","retiree")}
    write_json(out/"regression-summary.json",{"by_old_verdict":summary,"replacements_pending_review":sum(r["sort_V5"]=="remplacee" for r in rows),"replacement_thumbnails":len(pics),"missing_replacement_thumbnails":sum(bool(r["erreur_vignette"]) for r in rows)})
    fonts={k:ImageFont.truetype(v,n) for k,v,n in (("title",BOLD,36),("heading",BOLD,24),("label",FONT,20),("small",FONT,17))}
    W,H=1800,2510;mx=46;gap=24;cw=(W-2*mx-gap)//2;ch=445
    for page in range(5):
        im=Image.new("RGB",(W,H),"#f7f6f1");draw=ImageDraw.Draw(im)
        draw.text((mx,26),"CIMES / Regression V5 - audit Claude",font=fonts["title"],fill="#183d30")
        draw.text((mx,77),f"Planche {page+1}/5  |  50 lieux historiques  |  Nouveaux visuels a controler",font=fonts["label"],fill="#48564e")
        for idx,r in enumerate(rows[page*10:(page+1)*10]):
            x=mx+(idx%2)*(cw+gap);y=132+(idx//2)*(ch+12)
            draw.rounded_rectangle((x,y,x+cw,y+ch),radius=15,fill="white",outline="#d7ddd7",width=2)
            draw.text((x+14,y+10),f"{r['numero']}  {r['lieu'][:75]}",font=fonts["heading"],fill="#183d30")
            draw.text((x+14,y+42),f"{r['commune']} | Avant : {r['ancien_verdict']} | V5 : {r['sort_V5']}",font=fonts["label"],fill="#48564e")
            for k,line in enumerate(wrap(draw,"Avant : "+r["ancienne_photo"],fonts["small"],cw-30)[:2]):
                draw.text((x+14,y+72+21*k),line,font=fonts["small"],fill="#48564e")
            box=(x+14,y+119,x+cw-14,y+345);draw.rectangle(box,fill="#ecede8")
            if r["numero"] in pics:
                pic=ImageOps.contain(pics[r["numero"]],(box[2]-box[0],box[3]-box[1]))
                im.paste(pic,(box[0]+(box[2]-box[0]-pic.width)//2,box[1]+(box[3]-box[1]-pic.height)//2))
            else:
                label={"conservee":"Meme photo que l'audit initial","retiree":"Aucune photo V5","remplacee":"Vignette indisponible : non evaluee"}[r["sort_V5"]]
                draw.text((x+30,y+215),label,font=fonts["label"],fill="#48564e")
            for k,line in enumerate(wrap(draw,"Apres : "+(r["nouvelle_photo"] or "aucune"),fonts["small"],cw-30)[:2]):
                draw.text((x+14,y+352+21*k),line,font=fonts["small"],fill="#48564e")
            draw.text((x+14,y+406),"Verdict V5 : "+(r["nouveau_verdict"] or "a controler" if r["nouvelle_photo"] else "sans photo"),font=fonts["small"],fill="#183d30")
        im.save(out/f"regression-planche-{page+1:02d}.png")
    print("CASTLE_V5_REGRESSION",json.dumps(summary),flush=True)

def main():
    parser=argparse.ArgumentParser()
    for k in ("results","plan","output","reference"):
        parser.add_argument("--"+k,type=pathlib.Path,required=True)
    a=parser.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    fixtures()
    with a.reference.open(encoding="utf-8") as f:refs=list(csv.DictReader(f,delimiter="|"))
    assert len(refs)==50 and collections.Counter(r["verdict"] for r in refs)=={"correct":24,"incorrect":20,"incertain":6}
    rows=json.loads((a.results/"results.json").read_text())
    meta=json.loads((a.results/"metadata.json").read_text())
    members=json.loads((a.results/"category-members.json").read_text())
    plan={r["id"]:r for r in json.loads(a.plan.read_text())}
    original=sorted([r for r in rows if r["candidates"]],key=lambda r:r["id"])
    assert len(original)==868 and len({r["id"] for r in original})==868
    by_id={r["id"]:r for r in original}
    old_ids={r["id"] for r in refs}
    assert old_ids=={r["id"] for r in random.Random(OLD_SEED).sample(original,50)}
    for ref in refs:
        assert str(by_id[ref["id"]]["candidates"][0]["pageid"])==ref["pageid"],ref
    old_ref={r["id"]:r for r in refs}
    cp=a.output/"coverage-progress.json"
    processed=json.loads(cp.read_text()) if cp.exists() else []
    done={r["id"] for r in processed}
    assert len(done)==len(processed) and done<=set(by_id),"Invalid checkpoint IDs"
    for r in processed:
        assert r['name']==by_id[r['id']]['name'] and r['rarity']==by_id[r['id']]['rarity'],"Checkpoint identity mismatch"
    # Evaluate old sample first, but never let the reference verdict influence ranking.
    ordered=[by_id[r["id"]] for r in refs]+[r for r in original if r["id"] not in old_ids]
    def checkpoint():
        write_json(cp,processed)
        counts=collections.defaultdict(collections.Counter)
        for row in original:counts[row["rarity"]]["v4"]+=1
        for row in processed:
            c=counts[row["rarity"]];c["processed"]+=1
            if row["candidates"]:c["v5"]+=1
            elif row.get("commune_unresolved"):c["unresolved"]+=1
            else:c["rejected"]+=1
        result={}
        for tier,c in counts.items():
            result[tier]={"v4":c["v4"],"processed":c["processed"],"v5":c["v5"],"rejected":c["rejected"],"unresolved":c["unresolved"],"coverage_pct":round(100*c["v5"]/c["v4"],2) if c["processed"]==c["v4"] else None}
        kept=sum(bool(r["candidates"]) for r in processed)
        unresolved=sum(bool(r.get("commune_unresolved")) for r in processed)
        summary={"denominator_v4":868,"processed":len(processed),"v5_with_candidate":kept,"v5_without_candidate":len(processed)-kept,"commune_unresolved":unresolved,"coverage_pct":round(100*kept/868,2) if len(processed)==868 else None,"by_rarity":result,"visual_validated":0,"published":0}
        write_json(a.output/"coverage-summary.json",summary)
        print("CASTLE_V5_COVERAGE",json.dumps(summary),flush=True)
    for r in ordered:
        if r["id"] in done:continue
        p=plan[r["id"]]
        ref=old_ref.get(r["id"])
        try:
            if ref:
                locality,insee=ref["commune"],ref["code_insee"]
            else:
                for attempt in range(3):
                    try:
                        locality,insee=commune(p)
                        break
                    except (TimeoutError,urllib.error.URLError) as exc:
                        # Backoff on transport failures only; do not retry an
                        # explicit HTTP rejection after the shared downloader.
                        if isinstance(exc,urllib.error.HTTPError) or attempt==2:
                            raise
                        time.sleep(10*(attempt+1))
        except Exception as e:
            checkpoint()
            write_json(a.output/"coverage-blocker.json",{"id":r["id"],"error":str(e)})
            raise
        best,reasons=candidates(p,r,meta,members,locality) if insee else ([],{"commune_unresolved":1})
        processed.append({**r,"commune":locality,"code_insee":insee,"commune_unresolved":not bool(insee),"candidates":best[:5],"v5_candidate_count":len(best),"candidate_rejections":reasons})
        if len(processed)%25==0:checkpoint()
    checkpoint()
    assert len(processed)==868
    coverage=[{"id":r["id"],"lieu":r["name"],"commune":r["commune"],"rarete":r["rarity"],"candidats_v5":r["v5_candidate_count"],"photo_v5":r["candidates"][0]["file"] if r["candidates"] else "","commune_non_resolue":r["commune_unresolved"]} for r in processed]
    csv_rows(a.output/"coverage-868.csv",coverage)
    # Uniform sample without replacement from the entire retained population.
    pool=sorted([r for r in processed if r["candidates"] and r["id"] not in old_ids],key=lambda r:r["id"])
    assert len(pool)>=50,"Insufficient retained candidates"
    sample=random.Random(NEW_SEED).sample(pool,50)
    assert not old_ids.intersection(r["id"] for r in sample)
    write_json(a.output/"selection.json",sample)
    write_json(a.output/"selection-summary.json",{"seed":NEW_SEED,"retained_population_excluding_old_sample":len(pool),"sample_size":50,"method":"uniform without replacement, frozen before downloading thumbnails","old_ids_excluded":50,"visual_validated":0,"published":0})
    regression_report(a.output,refs,by_id,processed)
if __name__=="__main__":main()
