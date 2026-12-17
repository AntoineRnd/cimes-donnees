"""Validate final photo closure; build a safe, unpublished delivery overlay.
Never rewrite the immutable rarity registry or download/search for images.
"""
import argparse,collections,json,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
def read(p):return json.loads(p.read_text(encoding="utf-8-sig"))
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=pathlib.Path)
    args=parser.parse_args()
    base=ROOT/"data/photo-approved"
    owners={}
    counts={}
    held=read(ROOT/"data/photo-audit/family-v6-holds.json")["holds"]
    holds={r["id"] for r in held}
    overlay=read(ROOT/"data/photo-audit/catalogue-exclusions.json")
    excluded=set(overlay["remove_place_ids"])
    assert excluded=={"w533807080","w95197572","w309114310"}<=holds
    assert {r["id"] for r in overlay["exclusions"]}==excluded
    assert set(overlay["photo_only_hold_ids"])=={"w139253125","w183918684","w53152339","w88917953"}<=holds
    manifest=read(ROOT/"data/photo-audit/family-v6-final-decisions.json")
    decisions=manifest["decisions"]
    assert len(decisions)==len({r["id"] for r in decisions})==277
    assert collections.Counter(r["verdict"] for r in decisions)=={"correct":186,"incorrect":48,"incertain":43}
    crop=[]
    for name,total in (("chateaux-remarquables",279),("chapelles",222),("lacs",85),("cascades",92),("lacs-classiques-sondage",175)):
        doc=read(base/(name+".json"))
        assert doc["approved_count"]==len(doc["photos"])==total
        counts[name]=total
        if name in ("chapelles","lacs","cascades"):
            assert doc["family_closed"] is True
        for r in doc["photos"]:
            assert r["id"] not in owners and r["id"] not in holds
            assert r["licence"] and r["license_url"] and r["auteur"] and r["source_commons"] and r["photo_url"]
            assert r["validation"]==("accepted_by_family_sample_not_individually_reviewed" if name.endswith("sondage") else "correct")
            owners[r["id"]]=r
            if r.get("recadrage"):
                spec=r["recadrage"];w,h=r["largeur_px"],r["hauteur_px"];n=min(w,h);x=(w-n)//2;y=(h-n)//2
                assert spec["required"] and spec["mode"]=="center_crop" and spec["status"]=="required_before_display"
                assert spec["source_rect_px"]==[x,y,x+n,y+n]
                crop.append(r["id"])
    assert set(crop)=={"a162159118","a418773782","a529646020"}
    for d in decisions:
        if d["verdict"]=="correct":
            r=owners[d["id"]];assert str(r["pageid"])==str(d["pageid"]) and r["fichier"]==d["fichier"]
        else:
            assert d["id"] not in owners
    # Stage a true filtered list for the catalogue delivery, never rewrite the source.
    registry=read(ROOT/"rarity-frozen-v1.json")
    assert len(registry)==181727 and excluded<=set(registry)
    filtered={k:v for k,v in registry.items() if k not in excluded}
    assert len(filtered)==len(registry)-3 and all(registry[k]==v for k,v in filtered.items())
    # Pending crop must not be used by a delivery that has not implemented the recipe.
    publication_ready={k:v for k,v in owners.items() if k not in crop}
    assert len(owners)==853 and len(publication_ready)==850
    summary={"counts":counts,"human_validated":678,"sample_accepted_provisional":175,"new_human_validated":186,"crop_required_before_display":sorted(crop),"catalogue_removed_ids":sorted(excluded),"catalogue_count_before":len(registry),"catalogue_count_after":len(filtered),"published":0}
    if args.out:
        args.out.mkdir(parents=True,exist_ok=True)
        for name,obj in (("summary",summary),("catalogue-allowed-ids",sorted(filtered)),("staged-photo-ready-excluding-pending-crops",publication_ready),("pending-center-crops",{k:owners[k] for k in crop})):
            (args.out/(name+".json")).write_text(json.dumps(obj,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print("CIMES_CLOSURE_OK",json.dumps(summary,ensure_ascii=False))
if __name__=="__main__":main()
