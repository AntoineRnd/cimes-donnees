"""CPU CLIP screening, never identity validation. Calibrate on 50 known V5 thumbnails,
then score one frozen V6 candidate per place. No publishing or automatic final acceptance."""
import argparse,collections,csv,json,pathlib,math,time
from PIL import Image
from photo_v6_castle_work import read,seed_cache,fetch,labels,key
from photo_v5_castle_full_audit import write_json,csv_rows

CLASSES={
"exterieur_ancien":["a clear wide exterior photograph of a historic castle or manor house filling much of the picture","a full view of the facade of a historic palace or a fortress, outdoors in daylight","a photograph of a medieval castle ruin as the central subject, clearly visible"],
"interieur":["a photograph inside an ornate historic room or lobby","an interior photograph of a hall or salon"],
"detail":["a close-up of an architectural detail, ornate cornice, door or window","a photograph of a gate, railing, balcony, portal or fence"],
"route_parc":["a landscape photograph of a path, road, park, garden or playground","a scenic view from a castle overlooking a street or a landscape"],
"personne":["a portrait photo of a person","a photo with people as the main subject"],
"lointain":["a landscape in which a tiny castle is far away in the background","a distant building obscured by fog, trees or other objects"],
"autre":["a modern shopping center or apartment tower","a map, illustration, sign or archival graphic"],
}
def main():
    p=argparse.ArgumentParser()
    for k in ("v5","metadata","human","labels","out"):p.add_argument("--"+k,type=pathlib.Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
    import torch
    from transformers import CLIPModel,CLIPProcessor
    torch.set_num_threads(2)
    model_id="openai/clip-vit-base-patch32"
    model=CLIPModel.from_pretrained(model_id).eval()
    processor=CLIPProcessor.from_pretrained(model_id)
    names=list(CLASSES);prompts=[s for group in CLASSES.values() for s in group]
    with torch.inference_mode():
        emb=model.get_text_features(**processor(text=prompts,padding=True,return_tensors="pt"))
        emb=torch.nn.functional.normalize(emb,dim=-1)
        grouped=[];i=0
        for group in CLASSES.values():
            grouped.append(emb[i:i+len(group)].mean(0));i+=len(group)
        text=torch.nn.functional.normalize(torch.stack(grouped),dim=-1)
    def score(paths):
        results=[]
        for start in range(0,len(paths),8):
            batch=paths[start:start+8];imgs=[]
            for path in batch:
                with Image.open(path) as im:imgs.append(im.convert("RGB"))
            inputs=processor(images=imgs,return_tensors="pt")
            with torch.inference_mode():
                features=torch.nn.functional.normalize(model.get_image_features(**inputs),dim=-1)
                logits=(features@text.T)*model.logit_scale.exp()
                probs=logits.softmax(dim=-1).tolist()
            for row in probs:
                strongest=max(range(len(row)),key=lambda i:row[i])
                results.append({"classe_clip":names[strongest],"score_exterieur":round(row[0],6),"marge_exterieur":round(row[0]-max(row[1:]),6),**{f"clip_{n}":round(v,6) for n,v in zip(names,row)}})
        return results
    # Calibration is explicitly not an independent test and not confidence in identity.
    lab=read(a.labels);sample=read(a.v5/"selection.json")
    assert len(lab)==len(sample)==50
    for i,(l,r) in enumerate(zip(lab,sample),1):
        assert int(l["numero"])==i and l["id"]==r["id"] and str(l["pageid"])==str(r["candidates"][0]["pageid"])
    vals=score([a.v5/"vignettes"/f"{i:02d}.jpg" for i in range(1,51)])
    calibration=[{**l,**v} for l,v in zip(lab,vals)]
    # Fixed threshold grid, conservative: at least 8 correct and zero wrong or uncertain retained.
    options=[]
    for threshold in (0.50,0.60,0.70,0.80,0.90,0.95):
        subset=[r for r in calibration if r["classe_clip"]=="exterieur_ancien" and r["score_exterieur"]>=threshold and r["marge_exterieur"]>=0.15]
        good=sum(r["verdict"]=="correct" for r in subset)
        options.append({"threshold":threshold,"kept":len(subset),"correct":good,"not_correct":len(subset)-good})
    valid=[r for r in options if r["correct"]>=8 and r["not_correct"]==0]
    threshold=max(valid,key=lambda r:(r["kept"],r["threshold"]))["threshold"] if valid else None
    csv_rows(a.out/"clip-calibration-50.csv",calibration)
    report={"model":model_id,"calibration_threshold_grid":options,"chosen_threshold":threshold,"margin_min":0.15,"warning":"CLIP scores are comparative prompt scores, not calibrated probabilities of correct location. Threshold fitted on V5 labels; no independent precision claim.","published":0}
    write_json(a.out/"clip-calibration-summary.json",report)
    print("CLIP_CALIBRATION",json.dumps(report),flush=True)
    cache=a.human/"cache";seed_cache(a.v5,cache)
    known=labels(a.v5,a.labels)
    pool=sorted([r for r in read(a.metadata/"v6-candidates.json") if r["candidates"]],key=lambda r:r["id"])
    rows=[];pending=[];pause=False
    def flush():
        if pending:
            values=score([t[2] for t in pending])
            for (r,c,path),v in zip(pending,values):
                passed=threshold is not None and v["classe_clip"]=="exterieur_ancien" and v["score_exterieur"]>=threshold and v["marge_exterieur"]>=.15
                rows.append({"id":r["id"],"lieu":r["name"],"commune":r["commune"],"rarete":r["rarity"],"pageid":c["pageid"],"fichier":c["file"],"commons":c["page"],"licence":c["licence"],"license_url":c["license_url"],"auteur":c["artist"],"verdict_anterieur_meme_photo":known.get(key(r,c),""),"etat_filtre":"candidat_preselection_visuelle" if passed else "a_revoir_ou_rejeter","erreur_vignette":"",**v})
            pending.clear()
        if rows:
            csv_rows(a.out/"clip-v6-scores.csv", rows)
            print("CLIP_PROGRESS",len(rows),len(pool),flush=True)
    for r in pool:
        c=r["candidates"][0]
        try:
            if pause and not (cache/(str(c["pageid"])+".jpg")).exists():raise RuntimeError("Service limité : téléchargement suspendu")
            path=fetch(c,cache);pending.append((r,c,path))
        except Exception as e:
            if getattr(e,"code",None) in (429,503):pause=True
            rows.append({"id":r["id"],"lieu":r["name"],"commune":r["commune"],"rarete":r["rarity"],"pageid":c["pageid"],"fichier":c["file"],"commons":c["page"],"licence":c["licence"],"license_url":c["license_url"],"auteur":c["artist"],"verdict_anterieur_meme_photo":known.get(key(r,c),""),"etat_filtre":"image_indisponible","erreur_vignette":str(e),"classe_clip":"","score_exterieur":"","marge_exterieur":"",**{f"clip_{n}":"" for n in names}})
        if len(pending)>=8:flush()
    flush()
    assert len(rows)==len(pool)
    summary={**report,"candidates":len(rows),"results":dict(collections.Counter(r["etat_filtre"] for r in rows)),"by_rarity":{tier:dict(collections.Counter(r["etat_filtre"] for r in rows if r["rarete"]==tier)) for tier in ("remarquable","classique","exceptionnelle")},"visual_validated":0}
    write_json(a.out/"clip-summary.json",summary)
    print("CLIP_SUMMARY",json.dumps(summary),flush=True)
    assert not summary["results"].get("image_indisponible"),"Incomplete visual scoring, preserve partial result"
if __name__=="__main__":main()
