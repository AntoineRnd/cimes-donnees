"""Conservative Commons discovery for named public POIs.
No source, score, or geographic coordinate alone constitutes publication approval.
"""
import math
import re
import unicodedata

COMMONS="https://commons.wikimedia.org/w/api.php"
STOP=set("le la les de du des d l un une au aux the of".split())
GENERIC=set("fort porte tour pont eglise chapelle chateau parc jardin lac mont col sommet cascade source grotte monument musee fontaine lavoir site belvedere reserve ruines".split())

def words(value):
    value=unicodedata.normalize("NFKD",str(value or "").casefold())
    value="".join(c for c in value if not unicodedata.combining(c))
    return [w for w in re.findall(r"[a-z0-9]+",value) if w not in STOP]

def subject_tokens(name):
    tokens=words(name)
    return tokens if any(w not in GENERIC and len(w)>2 and not w.isdigit() for w in tokens) else []

def subject_match(name,label):
    target=subject_tokens(name)
    tokens=words(label)
    return bool(target) and any(tokens[i:i+len(target)]==target for i in range(len(tokens)-len(target)+1))

def title_terms(name):
    tokens=subject_tokens(name)
    if not tokens:return None
    return " ".join('intitle:"'+w+'"' for w in tokens[:6])

def locality_match(locality,label):
    t=words(locality)
    v=words(label)
    return bool(t) and any(v[i:i+len(t)]==t for i in range(len(v)-len(t)+1))

def near(p,coords,radius=300):
    for c in coords or []:
        try:
            lat,lon=float(c["lat"]),float(c["lon"])
            if math.hypot((lat-p["lat"])*111200,(lon-p["lon"])*111200*math.cos(math.radians(p["lat"])))<=radius:
                return True
        except (KeyError,ValueError,TypeError):
            continue
    return False

def discover(p,request,add):
    name=p.get("n","")
    query=title_terms(name)
    if not query:return {}
    evidence={}
    def remember(file,source,category=None):
        add(file,source)
        key=file.replace("_"," ").casefold()
        if category:evidence.setdefault(key,[]).append(category)

    # Reverse lookup of the public landmark, never the player's location.
    data=request("https://geo.api.gouv.fr/communes",{"lat":p["lat"],"lon":p["lon"],"fields":"nom","format":"json"})
    commune=data[0].get("nom","") if isinstance(data,list) and len(data)==1 else ""
    if commune:
        j=request(COMMONS,{"action":"query","list":"search","srnamespace":6,"srsearch":query+' "'+commune.replace('"','')+'"',"srlimit":12,"format":"json"})
        for row in j.get("query",{}).get("search",[]):
            file=row.get("title","").removeprefix("File:")
            if subject_match(name,file):
                remember(file,"localized-title" if locality_match(commune,file) else "localized-query")

    # Include secondary coordinates; they may describe the depicted object, but
    # are not assumed to be subject coordinates without corroboration.
    j=request(COMMONS,{"action":"query","list":"geosearch","gsnamespace":6,"gsprimary":"all","gscoord":str(p["lat"])+"|"+str(p["lon"]),"gsradius":300,"gslimit":50,"format":"json"})
    for row in j.get("query",{}).get("geosearch",[]):
        file=row.get("title","").removeprefix("File:")
        if subject_match(name,file):remember(file,"commons-geo-all")

    # Find the actual subject category even when OSM has no Wikidata ID.
    j=request(COMMONS,{"action":"query","list":"search","srnamespace":14,"srsearch":query,"srlimit":10,"format":"json"})
    cats=[r["title"] for r in j.get("query",{}).get("search",[]) if r.get("title","").startswith("Category:") and subject_match(name,r["title"])]
    cats=sorted(set(cats),key=lambda c:(not locality_match(commune,c),len(words(c.removeprefix("Category:"))),c))[:3]
    if cats:
        j=request(COMMONS,{"action":"query","titles":"|".join(cats),"prop":"coordinates","coprimary":"all","format":"json"})
        pages={r.get("title"):r for r in j.get("query",{}).get("pages",{}).values()}
        for cat in cats:
            local=near(p,pages.get(cat,{}).get("coordinates",[])) or locality_match(commune,cat)
            j=request(COMMONS,{"action":"query","list":"categorymembers","cmtitle":cat,"cmtype":"file","cmlimit":25,"format":"json"})
            for row in j.get("query",{}).get("categorymembers",[]):
                file=row.get("title","").removeprefix("File:")
                remember(file,"subject-category-local" if local else "subject-category",cat)
    return evidence

def evidence_rank(p,file,sources,coordinates=None):
    """Only queue for review; never authorize an image."""
    s=set(sources)
    match=subject_match(p.get("n",""),file)
    local=bool(s & {"commons-geo","commons-geo-all","localized-title"}) or near(p,coordinates)
    category=bool(s & {"subject-category","subject-category-local","wikidata-category"})
    if match and (local or "subject-category-local" in s):
        return "priority_review"
    if category and local:
        return "review"
    if category and match:
        return "review"
    return "weak"
