"""Grouped Wikidata and Commons read-only prefetch. No publication."""
import re
WD="https://www.wikidata.org/w/api.php"
COMMONS="https://commons.wikimedia.org/w/api.php"

def chunks(items,size=40):
    items=list(dict.fromkeys(items))
    for i in range(0,len(items),size):yield items[i:i+size]

def file_key(f):return str(f or "").removeprefix("File:").replace("_"," ").strip().casefold()

def prefetch_entities(places,request):
    ids=[p["wd"] for p in places if re.fullmatch(r"Q[1-9]\d*",str(p.get("wd","")))]
    out={}
    for group in chunks(ids):
        j=request(WD,{"action":"wbgetentities","ids":"|".join(group),"props":"claims|sitelinks","sitefilter":"frwiki","format":"json"})
        entities=j.get("entities",{})
        for q in group:
            if q in entities and "missing" not in entities[q]:out[q]=entities[q]
    return out

def p18(entity):
    return [v for c in entity.get("claims",{}).get("P18",[]) if c.get("rank")!="deprecated"
            for v in [c.get("mainsnak",{}).get("datavalue",{}).get("value")]
            if isinstance(v,str) and re.search(r"\.(jpg|jpeg|png|webp)$",v,re.I)]

def prefetch_files(files,request):
    out={}
    for group in chunks(files):
        j=request(COMMONS,{"action":"query","titles":"|".join("File:"+f for f in group),
            "prop":"imageinfo|coordinates","coprimary":"all","iiprop":"url|size|mime|extmetadata",
            "iiextmetadatafilter":"Artist|LicenseShortName|ImageDescription|LicenseUrl|AttributionRequired|Restrictions","iiurlwidth":320,"format":"json"})
        for page in j.get("query",{}).get("pages",{}).values():
            if page.get("imageinfo"):out[file_key(page["title"])]=page
    return out
