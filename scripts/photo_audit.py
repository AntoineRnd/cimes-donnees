"""Audit photo candidates without changing production. Commons + Wikidata + Wikipedia + Openverse.
Only existing public POI coordinates are queried, never user positions.
Candidates require manual review before publication."""
import argparse, json, pathlib, urllib.request, urllib.parse, time, math, re, unicodedata, collections
P=argparse.ArgumentParser()
P.add_argument('--region',default='rhone-alpes')
P.add_argument('--national',action='store_true')
P.add_argument('--grenoble',action='store_true')
P.add_argument('--limit',type=int,default=500)
P.add_argument('--direct-category',action='store_true')
P.add_argument('--title-search',action='store_true',help='Complement exact names with bounded title-token search')
P.add_argument('--missing-only',action='store_true',help='Sample only places without a photo reference')
from photo_title_search import title_query
from photo_identity_v2 import discover as discover_v2, evidence_rank, subject_match, near
from photo_batch_fast import prefetch_entities, prefetch_files, p18, file_key
from photo_deep_v3 import deep_discover, visual_penalty
P.add_argument('--fast-batch',action='store_true',help='Prefetch Wikidata entities and direct image metadata in groups')
P.add_argument('--fast-early',action='store_true',help='For classics only: stop at a strongly corroborated direct photo; still requires review')
P.add_argument('--request-cache',type=pathlib.Path,help='Optional reusable public-response cache; excludes failures')
P.add_argument('--offset',type=int,default=0)
P.add_argument('--diverse',action='store_true',help='Stratified local sample, not a coverage estimate')
P.add_argument('--name',default='',help='Filter exact test cases by normalized name substring')
P.add_argument('--output',default='photo-audit.json')
P.add_argument('--catalogue-root',default='data')
P.add_argument('--deep-v3',action='store_true',help='Bounded additional identity and photo sources')
P.add_argument('--ids-file',help='JSON list of exact catalogue IDs to audit')
P.add_argument('--identity-v2',action='store_true',help='Use local subject categories, titles and all coordinates')
P.add_argument('--national-sample',action='store_true',help='Deterministic regional/category sample of missing references')
a=P.parse_args()
UA={'User-Agent':'CimesPhotoAudit/1.0 (contact@novsite.fr)'}
errors=collections.Counter()
request_stats=collections.Counter()
fast_entities={};fast_files={}
import hashlib
if a.fast_early and not a.fast_batch:P.error('--fast-early requires --fast-batch')
if a.request_cache:a.request_cache.mkdir(parents=True,exist_ok=True)
# User visual feedback is scoped to the exact place and filename; never grants rights or publication approval.
calibration={}
for calibration_path in sorted(pathlib.Path(__file__).parent.glob('photo_calibration_*.json')):
    for row in json.loads(calibration_path.read_text(encoding='utf-8'))['entries']:
        calibration[(str(row['place_id']),row['file'])]=row
def request(url,params):
    cached=None
    if a.request_cache:
        cached=a.request_cache/(hashlib.sha256((url+'?'+urllib.parse.urlencode(sorted(params.items()))).encode()).hexdigest()+'.json')
        try:
            if time.time()-cached.stat().st_mtime<7*86400:
                data=json.loads(cached.read_text())
                if isinstance(data,(dict,list)) and not (isinstance(data,dict) and 'error' in data):
                    request_stats['cache_hits']+=1;return data
        except (OSError,ValueError):pass
    request_stats['network']+=1
    time.sleep(0.7)
    try:
        with urllib.request.urlopen(urllib.request.Request(url+'?'+urllib.parse.urlencode(params),headers=UA),timeout=25) as r:
            data=json.load(r)
            if isinstance(data,dict) and 'error' in data:
                errors['APIError']+=1;return {}
            if cached:
                try:
                    tmp=cached.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False));tmp.replace(cached)
                except OSError:pass
            return data
    except Exception as e:
        errors[type(e).__name__]+=1
        if getattr(e,'code',None) in (429,503):
            time.sleep(60)
        return {}
def norm(s):
    return re.sub(r'[^a-z0-9 ]',' ',unicodedata.normalize('NFKD',s.lower()).encode('ascii','ignore').decode())
# Conservative review queue: proximity alone never proves that a photo depicts a POI.
def classify(p, file, sources, metadata, coordinates=None):
    name=norm(p.get('n','')).strip()
    title=norm(file.rsplit('.',1)[0])
    # Strong subject warning only when the title starts with a secondary object.
    # Do not penalize cars/passersby or other incidental visual clutter.
    if re.match(r'^(?:les? |des |un |une )?(?:stickers?|autocollants?|poteau|pole|decret|decree)\b',title) and not re.search(r'\b(stickers?|autocollants?|poteau|decret)\b',name):
        return 'weak'
    stop={'le','la','les','de','du','des','d','l','un','une','au','aux'}
    generic={'mont','col','sommet','parc','jardin','fort','tour','eglise','chapelle','fontaine','lac','pont','mairie','chateau','belvedere','monument','musee','site','source','grotte','cascade'}
    words=[w for w in name.split() if w not in stop and w not in generic and len(w)>2]
    exact=bool(words) and (' '+name+' ') in (' '+title+' ')
    if a.identity_v2:
        exact=subject_match(p.get('n',''),file)
    both='commons-name' in sources and 'commons-geo' in sources
    nearby='commons-geo' in sources
    direct='wikidata' in sources
    desc=norm(re.sub(r'<[^>]+>',' ',metadata.get('ImageDescription',{}).get('value','')))
    depiction=norm(title+' '+desc)
    # Secondary objects and temporary events do not represent the place itself.
    secondary=r'\b(ping pong|table de tennis|boite a livres|bibliotheque de rue|banc|poubelle|mobilier urbain|aire de jeux|playground|concert|festival|manifestation|travaux|demolition|chantier|construction site|scaffolding|echafaudage|inauguration|marche de noel|parking|stationnement|panneau|signpost|plaque commemorative|selfie|statue|sculpture)\b'
    # Apply to the title, not incidental objects mentioned in the description.
    # An explicitly named sculpture or memorial may itself be the POI.
    secondary_hit=bool(re.search(secondary,title))
    if p.get('c') in ('monument','curiosite','fontaine') and exact and re.search(r'\b(statue|sculpture|plaque commemorative)\b',title):
        secondary_hit=bool(re.search(secondary.replace('|statue|sculpture','').replace('|plaque commemorative',''),title))
    if secondary_hit:
        # A construction or obstructed view can still be a useful fallback.
        if re.search(r'\b(travaux|chantier|construction site|scaffolding|echafaudage|parking|stationnement)\b',title) and (direct or (exact and both)):
            return 'review'
        return 'weak'
    suspect=bool(re.search(r'\b(logo|blason|carte|map|portrait|plan cadastral|coat of arms|flag|drapeau|gravure|dessin|painting|illustration|interieur|interior)\b',depiction))
    # A homonymous building must not be used for a natural landmark.
    if p.get('f') in ('cime','nature') and re.search(r'\b(mairie|hotel de ville|eglise|church|town hall|chapelle)\b',title):
        suspect=True
    if suspect:
        # Illustrations/interiors are candidates for review, not automatic exclusions.
        # A mismatch between natural landmark and building remains an identity warning.
        if p.get('f') in ('cime','nature') and re.search(r'\b(mairie|hotel de ville|eglise|church|town hall|chapelle)\b',title):
            return 'reject'
        return 'review' if direct or (exact and both) else 'weak'
    if exact and nearby:
        return 'priority_review'
    if direct and exact:
        return 'priority_review'
    if direct or 'existing' in sources or both or ('wikidata-category' in sources and exact):
        return 'review'
    if a.identity_v2:
        return evidence_rank(p,file,sources,coordinates)
    # Name alone cannot distinguish homonyms in different cities.
    # Retain as weak candidate only; never rank ahead of localized evidence.
    return 'weak'
def distance(p):
    return math.hypot((p['lat']-45.1885)*111.2,(p['lon']-5.7245)*78.3)
commons='https://commons.wikimedia.org/w/api.php'
def review_pages(p,results,pages,category_evidence):
    out=[]
    for page in pages:
        ii=next(iter(page.get('imageinfo',[])),{})
        md=ii.get('extmetadata',{})
        lic=md.get('LicenseShortName',{}).get('value','')
        artist=md.get('Artist',{}).get('value','')
        if ii.get('mime') in ('image/jpeg','image/png','image/webp') and min(ii.get('width',0),ii.get('height',0))>=300 and artist and re.fullmatch(r'CC BY(?:-SA)? (?:1\.0|2\.0|2\.5|3\.0|4\.0)|CC0(?: 1\.0)?|Public domain|Domaine public',lic,re.I):
            file=page['title'].removeprefix('File:')
            sources=sorted({source for candidate, origins in results.items() if candidate.replace('_',' ').strip().casefold()==file.replace('_',' ').strip().casefold() for source in origins})
            quality=classify(p,file,sources,md,page.get('coordinates',[]))
            if a.deep_v3:
                if visual_penalty(p,file):quality='weak'
                elif quality=='weak' and ('depicts-p180' in sources or 'deep-p18' in sources) and subject_match(p.get('n',''),file):quality='review'
            feedback=calibration.get((str(p['id']),file),{})
            identity_assessment=feedback.get('identity_assessment','unverified')
            identity_hold=identity_assessment in ('suspected_mismatch','wrong_subject')
            if feedback.get('visual_feedback')=='rejected' or identity_assessment=='wrong_subject':
                quality='reject'
            elif identity_hold:
                quality='weak'
            # Preserve identity evidence for accepted weak candidates; visual review is separate.
            out.append({'file':file,'lic':lic,'license_url':md.get('LicenseUrl',{}).get('value'),'restrictions':md.get('Restrictions',{}).get('value'),'page':ii.get('descriptionurl'),'sources':sources,'category_evidence':category_evidence.get(file.replace('_',' ').casefold(),[]),'coordinates':page.get('coordinates',[]),'quality':quality,'visual_feedback':feedback.get('visual_feedback'),'identity_assessment':identity_assessment,'identity_hold':identity_hold,'visual_feedback_reason':feedback.get('reason'),'visual_hint':('illustration_or_other' if re.search(r'\b(gravure|dessin|painting|illustration|watercolor|aquarelle)\b',norm(file)) else 'unknown'),'thumb':ii.get('thumburl'),'artist':re.sub(r'<[^>]+>',' ',artist).strip(),'width':ii.get('width'),'height':ii.get('height'),'review_required':True})
    return out

def search(p):
    results={}
    def add(file,source):
        if file and re.search(r'\.(jpg|jpeg|png|webp)$',file,re.I):
            results.setdefault(file,[]).append(source)
    if p.get('img'):
        add(p['img'].removeprefix('File:'),'existing')
    if a.identity_v2:
        for (pid,file),feedback in calibration.items():
            if pid==str(p['id']) and feedback.get('visual_feedback') in ('preferred','accepted'):
                add(file,'visual-calibration')
    if p.get('wd'):
        e=fast_entities.get(p['wd'])
        if e is None:
            j=request('https://www.wikidata.org/w/api.php',{'action':'wbgetentities','ids':p['wd'],'props':'claims|sitelinks','sitefilter':'frwiki','format':'json'})
            e=j.get('entities',{}).get(p['wd'],{})
        else:request_stats['batched_entity_hits']+=1
        for file in p18(e):add(file,'wikidata')
        if a.fast_early and not p.get('img') and not any(pid==str(p['id']) for pid,_ in calibration):
            # Early exit only for a named, direct photo with nearby coordinates,
            # full metadata and no warning. Not approval or a visual assessment.
            direct_pages=[fast_files[file_key(file)] for file in p18(e) if file_key(file) in fast_files]
            direct_candidates=review_pages(p,results,direct_pages,{})
            good=[c for c in direct_candidates if c['quality']=='priority_review' and not c['identity_hold']
                  and subject_match(p.get('n',''),c['file']) and near(p,c['coordinates'],200)
                  and not visual_penalty(p,c['file']) and not c.get('restrictions')
                  and c.get('license_url') and c.get('thumb') and min(c['width'],c['height'])>=600]
            if good:
                request_stats['early_exits']+=1
                return good
        if a.direct_category:
            categories=[]
            for claim in e.get('claims',{}).get('P373',[]):
                value=claim.get('mainsnak',{}).get('datavalue',{}).get('value')
                if claim.get('rank')!='deprecated' and isinstance(value,str) and value.strip():
                    categories.append(value.removeprefix('Category:'))
            for category in sorted(set(categories))[:1]:
                j=request(commons,{'action':'query','list':'categorymembers','cmtitle':'Category:'+category,'cmtype':'file','cmlimit':10,'format':'json'})
                for row in j.get('query',{}).get('categorymembers',[]):
                    add(row.get('title','').removeprefix('File:'),'wikidata-category')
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
    if a.title_search and name:
        query=title_query(name)
        if query:
            j=request(commons,{'action':'query','list':'search','srnamespace':6,'srsearch':query,'srlimit':8,'format':'json'})
            for row in j.get('query',{}).get('search',[]):
                add(row.get('title','').removeprefix('File:'),'commons-title-tokens')
    category_evidence=discover_v2(p,request,add) if a.identity_v2 else {}
    recovered_qid=deep_discover(p,request,add) if a.deep_v3 else None
    out=[]
    if results:
        pages=[fast_files[file_key(f)] for f in results if file_key(f) in fast_files]
        names=[f for f in results if file_key(f) not in fast_files]
        request_stats['batched_file_hits']+=len(pages)
        for start in range(0,len(names),40):
            params={'action':'query','titles':'|'.join('File:'+f for f in names[start:start+40]),'prop':'imageinfo|coordinates' if a.identity_v2 else 'imageinfo','iiprop':'url|size|mime|extmetadata','iiextmetadatafilter':'Artist|LicenseShortName|ImageDescription|LicenseUrl|AttributionRequired|Restrictions','iiurlwidth':320,'format':'json'}
            if a.identity_v2:params['coprimary']='all'
            j=request(commons,params)
            pages.extend(j.get('query',{}).get('pages',{}).values())
        out=review_pages(p,results,pages,category_evidence)
    if a.identity_v2:
        out.sort(key=lambda c:(c.get('quality')=='reject',c.get('identity_hold',False),c.get('visual_feedback')!='preferred',c.get('visual_feedback')!='accepted',{'priority_review':0,'review':1,'weak':2,'reject':3}.get(c.get('quality'),4)))
    # Openverse is a discovery source only: non-Commons images need separate rights and hosting review.
    if name and (not out or (a.deep_v3 and not any(c.get('quality') in ('priority_review','review') for c in out))):
        j=request('https://api.openverse.org/v1/images/',{'q':name,'license':'cc0,pdm,by,by-sa','page_size':3})
        for row in j.get('results',[]):
            out.append({'source':'openverse','title':row.get('title'),'page':row.get('foreign_landing_url'),'lic':row.get('license'),'quality':'weak','review_required':True})
    return out
paths=sorted(pathlib.Path(a.catalogue_root).glob('*/lieux/*.json' if a.national else a.region+'/lieux/*.json'))
places={}
for path in paths:
    if path.name=='index.json':continue
    for p in json.loads(path.read_text()).get('elements',[]):
        if a.grenoble and distance(p)>10:continue
        if a.diverse and distance(p)>45:continue
        if a.name and norm(a.name).strip() not in norm(p.get('n','')):continue
        places.setdefault(str(p['id']),dict(p, audit_region=path.parent.parent.name))
if a.ids_file:
    ids=json.loads(pathlib.Path(a.ids_file).read_text())
    assert isinstance(ids,list) and len(ids)==len(set(ids)), 'Invalid ID list'
    assert set(ids)<=set(places), 'Missing requested IDs in catalogue'
    places={id:places[id] for id in ids}
missing=[p for p in places.values() if not p.get('img')]
rows=[]
queue=sorted((missing if a.missing_only else places.values()),key=lambda p:(bool(p.get('img')),str(p['id'])))
if a.national_sample:
    import hashlib
    groups=collections.defaultdict(list)
    for p in queue:
        if not p.get('img') and p.get('n') and not p.get('unnamed'):
            groups[(p['audit_region'],str(p.get('f') or 'autre'))].append(p)
    for g in groups.values():
        g.sort(key=lambda p:hashlib.sha256(('photo-v2:'+str(p['id'])).encode()).hexdigest())
    keys=sorted(groups)
    queue=[]
    from collections import deque
    groups={k:deque(v) for k,v in groups.items()}
    active=deque(keys)
    while active and len(queue)<a.offset+a.limit:
        k=active.popleft()
        queue.append(groups[k].popleft())
        if groups[k]:active.append(k)
elif a.diverse:
    import hashlib
    groups=collections.defaultdict(list)
    for p in queue:
        category=str(p.get('c') or p.get('f') or 'autre')
        if category in ('parc','monument'):
            continue
        groups[category].append(p)
    for g in groups.values():
        g.sort(key=lambda p:(bool(p.get('img')), distance(p)<10, hashlib.sha256(str(p['id']).encode()).hexdigest()))
    preferred=['sommet','col','cascade','lac','reserve','grotte','eglise','chapelle','lavoir','fontaine','chateau','ruines','pont','curiosite','belvedere','musee']
    keys=sorted(groups,key=lambda k:(preferred.index(k) if k in preferred else len(preferred),k))
    queue=[]
    while any(groups.values()):
        for k in keys:
            if groups[k]: queue.append(groups[k].pop(0))
selected_queue=queue[a.offset:a.offset+a.limit]
if a.fast_batch:
    fast_entities=prefetch_entities(selected_queue,request)
    fast_files=prefetch_files([f for e in fast_entities.values() for f in p18(e)],request)
for p in selected_queue:
    before=errors.copy()
    candidates=search(p)
    rows.append({'id':p['id'],'name':p.get('n'),'type':p.get('c'),'family':p.get('f'),'region':p.get('audit_region'),'lat':p['lat'],'lon':p['lon'],'existing':p.get('img'),'request_errors':dict(errors-before),'candidates':candidates})
    if len(rows)%20==0:print('Reviewed candidates for',len(rows),flush=True)
    if sum(errors.values())>=30:break
report={'total':len(places),'existing_references':len(places)-len(missing),'searched':len(rows),'with_candidates':sum(bool(r['candidates']) for r in rows),'errors':dict(errors),'results':rows}
report['quality_counts']=dict(collections.Counter(c.get('quality','weak') for row in rows for c in row['candidates']))
report['places_priority_review']=sum(any(c.get('quality')=='priority_review' for c in row['candidates']) for row in rows)
report['existing_audited']=sum(bool(r['existing']) for r in rows)
report['existing_with_licensed_candidate']=sum(any('existing' in c.get('sources',[]) for c in r['candidates']) for r in rows if r['existing'])
report['new_priority_places']=sum(not r['existing'] and any(c.get('quality')=='priority_review' for c in r['candidates']) for r in rows)
report['missing_audited']=sum(not r['existing'] for r in rows)
report['missing_with_review_candidates']=sum(not r['existing'] and any(c.get('quality') in ('priority_review','review') for c in r['candidates']) for r in rows)
report['missing_with_weak_only']=sum(not r['existing'] and any(c.get('quality')=='weak' for c in r['candidates']) and not any(c.get('quality') in ('priority_review','review') for c in r['candidates']) for r in rows)
report['missing_without_candidates']=sum(not r['existing'] and not r['candidates'] for r in rows)
report['offset']=a.offset
report['next_offset']=a.offset+len(rows)
report['automatically_approved']=0
report['identity_v2']=a.identity_v2
report['deep_v3']=a.deep_v3
report['fast_batch']=a.fast_batch
report['request_stats']=dict(request_stats)
report['sample_mode']='national_region_family_balanced' if a.national_sample else 'diverse_categories_within_45km' if a.diverse else 'default'
report['sample_regions']=dict(collections.Counter(r['region'] for r in rows))
report['sample_families']=dict(collections.Counter(r['family'] for r in rows))
report['requested']=a.limit
report['complete']=len(rows)==a.limit
report['sample_types']=dict(collections.Counter(r['type'] for r in rows))
# A local HTML contact sheet makes visual review possible without downloading
# any image into the app. No candidate is approved by creating this sheet.
import html
def esc(v): return html.escape(str(v or ''),quote=True)
parts=['<!doctype html><meta charset="utf-8"><title>CIMES - revue photos</title><style>body{font:16px system-ui;background:#f8f3ea;color:#173d30;margin:24px}section{border-bottom:1px solid #ccc;padding:15px 0}.grid{display:flex;flex-wrap:wrap;gap:12px}article{width:240px;background:white;padding:10px;border-radius:8px}img{width:240px;height:150px;object-fit:contain;background:#eee}small{display:block;overflow-wrap:anywhere}</style><h1>CIMES - revue visuelle des photos</h1><p>Aucune validation automatique. Vérifier le lieu, le sujet et les droits.</p>']
photo_number=0
for row in rows:
    cs=[c for c in row['candidates'] if c.get('thumb') and (c.get('quality') in ('priority_review','review') or c.get('visual_feedback') in ('preferred','accepted','rejected') or 'existing' in c.get('sources',[]))]
    if a.diverse:
        others=[c for c in row['candidates'] if c.get('thumb') and c.get('quality')=='weak' and c not in cs]
        others.sort(key=lambda c:(not ('commons-name' in c.get('sources',[]) and 'commons-geo' in c.get('sources',[])), 'commons-name' not in c.get('sources',[])))
        cs=sorted(cs,key=lambda c:({'priority_review':0,'review':1,'weak':2,'reject':3}.get(c.get('quality'),4)))[:2]+others[:2]
    if not cs: continue
    parts.append('<section><h2>'+esc(row['name'])+' - '+esc(row['type'])+'</h2><small>'+esc(row['id'])+' | '+esc(row['lat'])+', '+esc(row['lon'])+'</small><div class="grid">')
    for c in cs:
        photo_number+=1
        parts.append('<article><strong>Photo '+str(photo_number).zfill(2)+'</strong><a href="'+esc(c['page'])+'"><img loading="lazy" referrerpolicy="no-referrer" src="'+esc(c['thumb'])+'"></a><b>'+esc(c['quality'])+'</b><small>'+esc(c.get('file'))+'</small><small>'+esc(c.get('artist'))+' | '+esc(c['lic'])+'</small><small>'+esc(', '.join(c.get('sources',[])))+'</small></article>')
    parts.append('</div></section>')
pathlib.Path('photo-review.html').write_text(''.join(parts),encoding='utf-8')
pathlib.Path(a.output).write_text(json.dumps(report,ensure_ascii=False,indent=2))
print({k:v for k,v in report.items() if k!='results'})
