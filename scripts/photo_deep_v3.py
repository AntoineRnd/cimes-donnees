"""Bounded complementary discovery. All results remain candidates."""
from photo_identity_v2 import COMMONS, subject_match, near
import re
WD="https://www.wikidata.org/w/api.php"
WP="https://fr.wikipedia.org/w/api.php"

def values(e,k):
    return [c.get("mainsnak",{}).get("datavalue",{}).get("value") for c in e.get("claims",{}).get(k,[]) if c.get("rank")!="deprecated"]

def resolve(p,request):
    if p.get("wd"):return p["wd"]
    j=request(WD,{"action":"wbsearchentities","search":p.get("n",""),"language":"fr","limit":5,"format":"json"})
    ids=[r["id"] for r in j.get("search",[]) if re.fullmatch(r"Q\d+",r.get("id",""))]
    if not ids:return None
    j=request(WD,{"action":"wbgetentities","ids":"|".join(ids),"props":"labels|aliases|claims","languages":"fr|en","format":"json"})
    matches=[]
    for q,e in j.get("entities",{}).items():
        names=[v.get("value","") for v in e.get("labels",{}).values()]+[v.get("value","") for vs in e.get("aliases",{}).values() for v in vs]
        coords=[{"lat":v.get("latitude"),"lon":v.get("longitude")} for v in values(e,"P625") if isinstance(v,dict)]
        if any(subject_match(p["n"],n) for n in names) and near(p,coords,200):
            matches.append(q)
    return matches[0] if len(matches)==1 else None

def deep_discover(p,request,add):
    q=resolve(p,request)
    if not q:return None
    j=request(WD,{"action":"wbgetentities","ids":q,"props":"claims|sitelinks","sitefilter":"frwiki","format":"json"})
    e=j.get("entities",{}).get(q,{})
    for f in values(e,"P18"):
        if isinstance(f,str):add(f,"deep-p18")
    j=request(COMMONS,{"action":"query","list":"search","srnamespace":6,"srsearch":"haswbstatement:P180="+q,"srlimit":25,"format":"json"})
    for r in j.get("query",{}).get("search",[]):add(r.get("title","").removeprefix("File:"),"depicts-p180")
    for cat in [v for v in values(e,"P373") if isinstance(v,str)][:2]:
        title="Category:"+cat.removeprefix("Category:")
        j=request(COMMONS,{"action":"query","list":"categorymembers","cmtitle":title,"cmtype":"file|subcat","cmlimit":50,"format":"json"})
        rows=j.get("query",{}).get("categorymembers",[])
        for r in rows:
            if r.get("ns")==6:add(r["title"].removeprefix("File:"),"deep-category")
        for r in [r for r in rows if r.get("ns")==14][:3]:
            sub=request(COMMONS,{"action":"query","list":"categorymembers","cmtitle":r["title"],"cmtype":"file","cmlimit":20,"format":"json"})
            for f in sub.get("query",{}).get("categorymembers",[]):add(f["title"].removeprefix("File:"),"deep-subcategory")
    title=e.get("sitelinks",{}).get("frwiki",{}).get("title")
    if title:
        j=request(WP,{"action":"query","titles":title,"prop":"images","imlimit":30,"format":"json"})
        for page in j.get("query",{}).get("pages",{}).values():
            for f in page.get("images",[]):add(f["title"].split(":",1)[-1],"wikipedia-gallery")
    return q

def visual_penalty(p,file):
    from photo_identity_v2 import words
    t=" ".join(words(file))
    n=" ".join(words(p.get("n","")))
    for pattern in (r"\b(blason|armoiries|logo|coat arms|drapeau|carte postale|gravure|dessin|plan cadastral)\b",r"\b(plaque|stickers|autocollants|panneau)\b"):
        if re.search(pattern,t) and not re.search(pattern,n):return True
    return False
