"""Record the two explicitly approved photo selections as a separate patch proposal.
The frozen candidate report is checked against the exact IDs and licensed files.
No production writes.
"""
import argparse,json,pathlib
from photo_reference_proposals import key,rights,request,COMMONS

APPROVED={"w213544978":("Q15944527","Ville-sous-Anjou 01.jpg"),"w169536185":("Q18611156","Manoir du Dick (3).jpg")}
def main():
    a=argparse.ArgumentParser()
    a.add_argument("--candidates",type=pathlib.Path,required=True)
    a.add_argument("--output",type=pathlib.Path,required=True)
    args=a.parse_args()
    rows={r["id"]:r for r in json.loads(args.candidates.read_text())}
    proposals=[]
    for i,(qid,file) in APPROVED.items():
        row=rows[i]
        assert row["qid"]==qid and row["identity"]["distance_m"]<=50
        c=next(c for c in row["candidates"] if key(c["file"])==key(file))
        assert c["metadata_pass"] and "frwiki_primary" in c["sources"]
        d=request(COMMONS,{"action":"query","titles":"File:"+file,"prop":"imageinfo","iiprop":"url|mime|size|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","format":"json"})
        p=next(iter(d["query"]["pages"].values()))
        assert key(p["title"])==key(file)
        ii=p["imageinfo"][0];r=rights(ii["extmetadata"])
        assert r["metadata_pass"] and ii["mime"] in ("image/jpeg","image/png","image/webp") and min(ii["width"],ii["height"])>=150
        proposals.append({"id":i,"qid":qid,"name":row["name"],"expected_old_img":None,"img":p["title"].removeprefix("File:"),"author":r["artist"],"license":r["license"],"license_url":r["license_url"],"source":ii["descriptionurl"],"visual_selection":"user_approved","publication":False})
    args.output.parent.mkdir(exist_ok=True,parents=True)
    args.output.write_text(json.dumps(proposals,ensure_ascii=False,indent=2))
    print("APPROVED_SELECTIONS_STAGED",len(proposals),flush=True)
if __name__=="__main__":main()
