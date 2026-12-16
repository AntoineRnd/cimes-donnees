"""V4 heritage pilot: read public monument lists once, join locally, no Wikidata.
Candidates are not approvals. Preserve source, identity and rights evidence."""
import argparse,collections,hashlib,html,json,pathlib,re,time,unicodedata,urllib.parse,urllib.request
from bs4 import BeautifulSoup
from photo_v4_join_pilot import load_catalogue,photo_name,licence,BatchAPI,COMMONS,chunks,file_key
from photo_v4_recover import coords,distance,load_frozen
from rarity_frozen_delivery import EXPECTED
PAGES={
"38":["Liste des monuments historiques de l'Isère","Liste des monuments historiques de Crémieu","Liste des monuments historiques de Grenoble","Liste des monuments historiques de La Côte-Saint-André","Liste des monuments historiques de Vienne"],
"29":["Liste des monuments historiques du Finistère (A-O)","Liste des monuments historiques du Finistère (P-Z)","Liste des monuments historiques du Faou","Liste des monuments historiques de Landerneau","Liste des monuments historiques de Locronan","Liste des monuments historiques de Morlaix","Liste des monuments historiques de Penmarc'h","Liste des monuments historiques de Quimper","Liste des monuments historiques de Quimperlé","Liste des monuments historiques de Saint-Pol-de-Léon"]}
LABELS=("classique","remarquable","exceptionnelle")
def norm(s):
    s=unicodedata.normalize("NFKD",str(s or "").casefold())
    return " ".join(re.findall(r"[a-z0-9]+","".join(c for c in s if not unicodedata.combining(c))))
def refs(s):return set(re.findall(r"\bPA[0-9A-Z]{8}\b",str(s or "").upper()))
def place_refs(p):
    return set().union(*(refs(p.get(k)) for k in ("ref:mhs","ref_mhs","mhs","merimee","ref","mh","P380")))
def img_filename(img):
    for obj in [img.parent,img]:
        for k in ("href","resource","src"):
            v=urllib.parse.unquote(str(obj.get(k,"")))
            if "/wiki/Fichier:" in v or "/wiki/File:" in v:
                return photo_name(re.split(r"/wiki/(?:Fichier|File):",v,maxsplit=1)[1])
            if v.startswith("./Fichier:") or v.startswith("./File:"):return photo_name(v.split(":",1)[1])
            if "/commons/thumb/" in v:
                parts=urllib.parse.urlparse(v).path.split("/")
                if len(parts)>=3:return photo_name(parts[-2])
            if "/commons/" in v:return photo_name(urllib.parse.urlparse(v).path.split("/")[-1])
    return None
def row_coords(tr):
    for tag in tr.select(".geo"):
        match=re.search(r"(-?\d+(?:\.\d+)?)\s*;\s*(-?\d+(?:\.\d+)?)",tag.get_text(" ",strip=True))
        if match:
            a,b=map(float,match.groups())
            if 40<=a<=52 and -7<=b<=10:return (a,b)
    for tag in tr.select("a[href]"):
        match=re.search(r"params=(\d+(?:\.\d+)?)_N_(-?\d+(?:\.\d+)?)_([EW])(?:_|&|$)",urllib.parse.unquote(tag["href"]))
        if match:
            a,b,d=match.groups();return (float(a),float(b)*(-1 if d=="W" else 1))
    return None
def parse(body,url,dep):
    soup=BeautifulSoup(body,"html.parser")
    result=[]
    for tr in soup.select("table tr"):
        cells=tr.find_all("td",recursive=False)
        if len(cells)<5:continue
        r=set()
        for cell in cells:
            r.update(refs(cell.get_text(" ",strip=True)))
            for link in cell.select("a[href]"):
                if "pop.culture.gouv.fr" in link["href"] or "culture.gouv.fr" in link["href"]:r.update(refs(link["href"]))
        if len(r)!=1:continue
        imgs=list(dict.fromkeys(n for img in cells[-1].select("img") if (n:=img_filename(img))))
        if len(imgs)!=1:continue
        result.append({"ref":next(iter(r)),"name":cells[0].get_text(" ",strip=True),"commune":cells[1].get_text(" ",strip=True),"coords":row_coords(tr),"file":imgs[0],"source":url,"department":dep})
    return result
def choose(p,items):
    """Exact reference first, otherwise unique exact normalized name + nearby subject."""
    pr=place_refs(p);pt=coords(p)
    exact=[r for r in items if r["ref"] in pr]
    if exact:
        # Never silently ignore a geographic contradiction.
        eligible=[r for r in exact if not (pt and r["coords"] and distance(pt,r["coords"])>2000)]
        method="merimee_exact"
    else:
        n=norm(p.get("n"))
        eligible=[r for r in items if len(n)>=8 and norm(r["name"])==n and pt and r["coords"] and distance(pt,r["coords"])<=150]
        method="exact_name_near_subject"
    unique={(r["ref"],file_key(r["file"])):r for r in eligible}
    if len(unique)!=1:return None
    r=next(iter(unique.values()))
    return {**r,"method":method,"subject_distance_m":round(distance(pt,r["coords"])) if pt and r["coords"] else None}
def main():
    p=argparse.ArgumentParser()
    for arg in ("catalogue","registry","departments","output","cache"):
        p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args();start=time.monotonic();a.cache.mkdir(parents=True,exist_ok=True)
    rarity=load_frozen(a.registry,EXPECTED);assert collections.Counter(rarity.values())=={0:122109,1:56086,2:3532}
    places=load_catalogue(a.catalogue)
    deps=json.loads(a.departments.read_text());assert deps["registry_sha256"]==EXPECTED
    errors=[];tables=[];page_calls=0
    for dep,titles in PAGES.items():
        for title in titles:
            url="https://fr.wikipedia.org/wiki/"+urllib.parse.quote(title.replace(" ","_"))
            f=a.cache/(hashlib.sha256(url.encode()).hexdigest()+".html")
            try:
                if not f.exists():
                    page_calls+=1;time.sleep(.8)
                    req=urllib.request.Request(url,headers={"User-Agent":"CIMES-PhotoAudit/4.0 (https://github.com/AntoineRnd/cimes-donnees; public heritage tables)"})
                    with urllib.request.urlopen(req,timeout=30) as resp:body=resp.read(12_000_001)
                    assert len(body)<=12_000_000
                    f.write_bytes(body)
                rows=parse(f.read_bytes(),url,dep)
                if not rows:errors.append({"page":title,"error":"no image-reference rows parsed"})
                tables.extend(rows)
            except Exception as e:errors.append({"page":title,"error":str(e)[:200]})
    matches=[];seen=set();sample_count=0;all_missing=0;with_refs=0
    for dep,ids in deps["departments"].items():
        missing=[k for k in ids if k in rarity and not places[k].get("img") and k not in seen]
        all_missing+=len(missing)
        # Reproduce the 500-place pilot per department, then also examine all other missing IDs locally.
        missing.sort(key=lambda k:(rarity[k]!=2,hashlib.sha256(k.encode()).hexdigest()))
        sample=set(missing[:500]);sample_count+=len(sample)
        relevant=[r for r in tables if r["department"]==dep]
        for k in missing:
            seen.add(k);place=places[k];with_refs+=bool(place_refs(place))
            if r:=choose(place,relevant):
                matches.append({"id":k,"name":place.get("n"),"department":dep,"rarity":LABELS[rarity[k]],"in_original_pilot":k in sample,**r,"status":"identity_candidate_pending_rights"})
    api=BatchAPI(a.cache/"commons",budget=max(0,50-page_calls))
    # No extra metadata requests if source pages failed entirely.
    pages={}
    for group in chunks([r["file"] for r in matches],50):
        j=api(COMMONS,{"action":"query","titles":"|".join("File:"+n for n in group),"prop":"imageinfo|coordinates","coprimary":"all","iiprop":"url|size|mime|extmetadata","iiextmetadatafilter":"Artist|LicenseShortName|LicenseUrl|Restrictions","iiurlwidth":"330","redirects":"1"})
        query=j.get("query",{})
        for page in query.get("pages",{}).values():
            if page.get("imageinfo"):pages[file_key(page["title"])]=page
        for e in query.get("redirects",[])+query.get("normalized",[]):
            if file_key(e["to"]) in pages:pages[file_key(e["from"])]=pages[file_key(e["to"])]
    for r in matches:
        page=pages.get(file_key(r["file"]))
        if not page:continue
        ii=page["imageinfo"][0];rights=licence(ii.get("extmetadata",{}));pt=coords(places[r["id"]])
        ds=[distance(pt,q) for x in page.get("coordinates",[]) if x.get("globe","earth")=="earth" and (q:=coords(x)) and pt]
        if ds and min(ds)>2000:r["status"]="rejected_distance"
        elif not rights:r["status"]="licence_unconfirmed"
        elif min(ii.get("width",0),ii.get("height",0))<400:r["status"]="image_quality_hold"
        else:r.update(rights,status="candidate_pending_visual_review",thumb=ii.get("thumburl"),page=ii.get("descriptionurl"))
    summary={"frozen_sha256":EXPECTED,"table_rows":len(tables),"missing_in_departments":all_missing,"pilot_size":sample_count,"catalogue_merimee_refs":with_refs,"matches":len(matches),"pilot_matches":sum(r["in_original_pilot"] for r in matches),"methods":dict(collections.Counter(r["method"] for r in matches)),"statuses":dict(collections.Counter(r["status"] for r in matches)),"page_calls":page_calls,"commons_calls":api.calls,"wikidata_calls":0,"errors":errors,"metadata_errors":api.errors,"elapsed_seconds":round(time.monotonic()-start,1),"visual_validated":0,"published":0}
    a.output.mkdir(parents=True,exist_ok=True)
    for n,v in (("summary.json",summary),("heritage-table.json",tables),("candidates.json",matches)):
        (a.output/n).write_text(json.dumps(v,ensure_ascii=False,indent=2))
    print(json.dumps(summary,ensure_ascii=False),flush=True)
    assert tables,"No heritage rows recovered"
    assert not errors and not api.errors,"Partial evidence retained; source availability or parsing requires review"
if __name__=="__main__":main()
