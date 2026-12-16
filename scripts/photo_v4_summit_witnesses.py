"""Positive controls for summit photo discovery, including views from the valley.
Category membership is subject evidence, not visual or licence approval."""
import argparse,collections,json,pathlib
from photo_v4_join_pilot import BatchAPI,COMMONS,chunks,photo_name,licence,file_key,load_catalogue
from photo_v4_recover import coords,distance

WITNESSES={
 "n433265195":"Chamechaude",
 "n26862779":"Dent de Crolles",
 "n1508804918":"Le Moucherotte",
}
def main():
    p=argparse.ArgumentParser()
    for arg in ("catalogue","output"):
        p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    places=load_catalogue(a.catalogue)
    api=BatchAPI(a.output/"cache",budget=20)
    rows=[];summaries=[]
    for ident,name in WITNESSES.items():
        place=places[ident];assert place["c"]=="sommet" and coords(place)
        # Exact known-subject categories; no assumption that the camera is on the summit.
        j=api(COMMONS,{"action":"query","list":"categorymembers","cmtitle":"Category:"+name,"cmtype":"file","cmnamespace":"6","cmlimit":"100"})
        members=j.get("query",{}).get("categorymembers",[])
        files={m["pageid"]:m["title"] for m in members if photo_name(m["title"])}
        candidates=[]
        for group in chunks(list(files),50):
            j=api(COMMONS,{"action":"query","pageids":"|".join(map(str,group)),"prop":"imageinfo|coordinates","coprimary":"all","colimit":"max","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","iiurlwidth":"330"})
            for page in j.get("query",{}).get("pages",{}).values():
                if page.get("pageid") not in files or not page.get("imageinfo"):continue
                ii=page["imageinfo"][0];rights=licence(ii.get("extmetadata",{}))
                ds=[distance(coords(place),q) for c in page.get("coordinates",[]) if c.get("globe","earth")=="earth" and (q:=coords(c))]
                d=min(ds) if ds else None
                r={"id":ident,"name":name,"file":photo_name(page["title"]),"source_category":"Category:"+name,"camera_or_subject_distance_m":round(d) if d is not None else None,"thumb":ii.get("thumburl"),"page":ii.get("descriptionurl"),"status":"licence_unconfirmed"}
                # Distance cannot veto a known subject category alone. A remote
                # image still requires explicit visual identification before use.
                if rights and min(ii.get("width",0),ii.get("height",0))>=400 and ii.get("mime") in ("image/jpeg","image/png","image/webp"):
                    r.update(rights,status="candidate_pending_visual_review")
                candidates.append(r)
        rows.extend(candidates)
        summaries.append({"name":name,"category_files":len(files),"metadata_checked":len(candidates),"licensed_candidates":sum(r["status"]=="candidate_pending_visual_review" for r in candidates),"geotag_more_than_100m":sum(r["camera_or_subject_distance_m"] is not None and r["camera_or_subject_distance_m"]>100 for r in candidates),"geotag_more_than_10km":sum(r["camera_or_subject_distance_m"] is not None and r["camera_or_subject_distance_m"]>10000 for r in candidates)})
    summary={"witnesses":summaries,"api_calls":api.calls,"api_errors":api.errors,"visual_validated":0,"published":0}
    for n,v in (("summary.json",summary),("summit-candidates.json",rows)):
        (a.output/n).write_text(json.dumps(v,ensure_ascii=False,indent=2))
    print("SUMMIT_WITNESSES",json.dumps(summary,ensure_ascii=False),flush=True)
    assert not api.errors,"Commons unavailable; evidence preserved"
    assert all(r["category_files"]>=20 for r in summaries),"Known summit category retrieval incomplete; inspect before national expansion"
    assert all(r["licensed_candidates"]>0 for r in summaries),"No licensed candidate for a known summit"
if __name__=="__main__":main()
