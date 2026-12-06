"""Audit photo candidates without changing production. Commons + Wikidata + Wikipedia + Openverse.
Only existing public POI coordinates are queried, never user positions.
Candidates require manual review before publication."""
import argparse, json, pathlib, urllib.request, urllib.parse, time, math, re, unicodedata, collections
P=argparse.ArgumentParser()
P.add_argument('--region',default='rhone-alpes')
P.add_argument('--national',action='store_true')
P.add_argument('--grenoble',action='store_true')
P.add_argument('--limit',type=int,default=500)
P.add_argument('--output',default='photo-audit.json')
a=P.parse_args()
UA={'User-Agent':'CimesPhotoAudit/1.0 (contact@novsite.fr)'}
errors=collections.Counter()
def request(url,params):
    time.sleep(0.7)
    try:
        with urllib.request.urlopen(urllib.request.Request(url+'?'+urllib.parse.urlencode(params),headers=UA),timeout=25) as r:
            return json.load(r)
    except Exception as e:
        errors[type(e).__name__]+=1
        return {}
def norm(s):
    return re.sub(r'[^a-z0-9 ]',' ',unicodedata.normalize('NFKD',s.lower()).encode('ascii','ignore').decode())
# Conservative review queue: proximity alone never proves that a photo depicts a POI.
def classify(p, file, sources, metadata):
    name=norm(p.get('n','')).strip()
    title=norm(file.rsplit('.',1)[0])
    stop={'le','la','les','de','du','des','d','l','un','une','au','aux'}
    generic={'mont','col','sommet','parc','jardin','fort','tour','eglise','chapelle','fontaine','lac','pont','mairie','chateau','belvedere','monument','musee','site','source','grotte','cascade'}
    words=[w for w in name.split() if w not in stop and w not in generic and len(w)>2]
    exact=bool(words) and (' '+name+' ') in (' '+title+' ')
    both='commons-name' in sources and 'commons-geo' in sources
    direct='wikidata' in sources
    desc=norm(re.sub(r'<[^>]+>',' ',metadata.get('ImageDescription',{}).get('value','')))
    depiction=norm(title+' '+desc)
    suspect=bool(re.search(r'\b(logo|blason|carte|map|portrait|plan cadastral|coat of arms|flag|drapeau|gravure|dessin|painting|illustration|interieur|interior)\b',depiction))
    # A homonymous building must not be used for a natural landmark.
    if p.get('f') in ('cime','nature') and re.search(r'\b(mairie|hotel de ville|eglise|church|town hall|chapelle)\b',title):
        suspect=True
    if suspect:
        return 'reject'
    if exact and both:
        return 'priority_review'
    if direct and exact:
        return 'priority_review'
    if direct or exact or both:
        return 'review'
    return 'weak'
def distance(p):
    return math.hypot((p['lat']-45.1885)*111.2,(p['lon']-5.7245)*78.3)
commons='https://commons.wikimedia.org/w/api.php'
def search(p):
    results={}
    def add(file,source):
        if file and re.search(r'\.(jpg|jpeg|png|webp)$',file,re.I):
            results.setdefault(file,[]).append(source)
    if p.get('wd'):
        j=request('https://www.wikidata.org/w/api.php',{'action':'wbgetentities','ids':p['wd'],'props':'claims|sitelinks','sitefilter':'frwiki','format':'json'})
        e=j.get('entities',{}).get(p['wd'],{})
        for claim in e.get('claims',{}).get('P18',[]):
            add(claim.get('mainsnak',{}).get('datavalue',{}).get('value'),'wikidata')
        title=e.get('sitelinks',{}).get('frwiki',{}).get('title')
        if title:
            w=request('https://fr.wikipedia.org/w/api.php',{'action':'query','titles':title,'prop':'pageimages','piprop':'name','pilicense':'free','format':'json'})
            for page in w.get('query',{}).get('pages',{}).values(): add(page.get('pageimage'),'wikipedia')
    name=p.get('n','')
    if name:
        for mode,params in [('commons-name',{'list':'search','srnamespace':6,'srsearch':'"'+name.replace('"','')+'"','srlimit':5}),('commons-geo',{'list':'geosearch','gsnamespace':6,'gscoord':str(p['lat'])+'|'+str(p['lon']),'gsradius':200,'gslimit':10})]:
            j=request(commons,{'action':'query','format':'json',**params})
            for row in j.get('query',{}).get('search' if mode=='commons-name' else 'geosearch',[]):
                add(row.get('title','').removeprefix('File:'),mode)
    out=[]
    if results:
        j=request(commons,{'action':'query','titles':'|'.join('File:'+f for f in results),'prop':'imageinfo','iiprop':'url|extmetadata','iiextmetadatafilter':'Artist|LicenseShortName|ImageDescription','iiurlwidth':900,'format':'json'})
        for page in j.get('query',{}).get('pages',{}).values():
            ii=next(iter(page.get('imageinfo',[])),{})
            md=ii.get('extmetadata',{})
            lic=md.get('LicenseShortName',{}).get('value','')
            artist=md.get('Artist',{}).get('value','')
            if artist and re.fullmatch(r'CC BY(?:-SA)? [1-4]\.0|CC0|Public domain',lic,re.I):
                file=page['title'].removeprefix('File:')
                sources=results.get(file,[])
                quality=classify(p,file,sources,md)
                out.append({'file':file,'lic':lic,'page':ii.get('descriptionurl'),'sources':sources,'quality':quality,'review_required':True})
    # Openverse is a discovery source only: non-Commons images need separate rights and hosting review.
    if name and not out:
        j=request('https://api.openverse.org/v1/images/',{'q':name,'license':'cc0,pdm,by,by-sa','page_size':3})
        for row in j.get('results',[]):
            out.append({'source':'openverse','title':row.get('title'),'page':row.get('foreign_landing_url'),'lic':row.get('license'),'quality':'weak','review_required':True})
    return out
paths=sorted(pathlib.Path('data').glob('*/lieux/*.json' if a.national else a.region+'/lieux/*.json'))
places={}
for path in paths:
    if path.name=='index.json':continue
    for p in json.loads(path.read_text()).get('elements',[]):
        if a.grenoble and distance(p)>10:continue
        places.setdefault(str(p['id']),p)
missing=[p for p in places.values() if not p.get('img')]
rows=[]
for p in missing[:a.limit]:
    candidates=search(p)
    rows.append({'id':p['id'],'name':p.get('n'),'type':p.get('c'),'candidates':candidates})
    if len(rows)%20==0:print('Reviewed candidates for',len(rows),flush=True)
    if sum(errors.values())>=30:break
report={'total':len(places),'existing_references':len(places)-len(missing),'searched':len(rows),'with_candidates':sum(bool(r['candidates']) for r in rows),'errors':dict(errors),'results':rows}
report['quality_counts']=dict(collections.Counter(c.get('quality','weak') for row in rows for c in row['candidates']))
report['places_priority_review']=sum(any(c.get('quality')=='priority_review' for c in row['candidates']) for row in rows)
report['automatically_approved']=0
pathlib.Path(a.output).write_text(json.dumps(report,ensure_ascii=False,indent=2))
print({k:v for k,v in report.items() if k!='results'})
