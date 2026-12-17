"""Audit 200 randomly selected old photo references, without new discovery."""
import collections,csv,hashlib,html,io,json,pathlib,random,re,time,urllib.parse,urllib.request,urllib.error
from PIL import Image,ImageOps
from photo_final_review import sheet
R=pathlib.Path('.')
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def save(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
SEED=20261217
REF='f286448a96c1d44420cbfac1b6139e38d3b81b06'
UA='CIMES-PhotoAudit/9 (https://github.com/AntoineRnd/cimes-donnees; fixed-reference quality sample)'
reg=read(R/'rarity-frozen-v1.json')
assert hashlib.sha256((R/'rarity-frozen-v1.json').read_bytes()).hexdigest()=='6ac6fb55395d3ad23cd529bc448fe12dfcec8fdd34c1a7e431c67b8f45ab2db4'
tiers=('classique','remarquable','exceptionnelle')
reg={k:tiers[v] if type(v)==int else v for k,v in reg.items()}
root=R/'reference';aliases=read(root/'atlas-v1-delivery/aliases.json');overrides=read(root/'atlas-v1-delivery/canonical-overrides.json');places={}
for f in sorted((root/'enrichi').glob('*/lieux/*.json')):
 if f.name=='index.json':continue
 for r in read(f)['elements']:
  k=str(r['id'])
  if k not in aliases:places.setdefault(k,r)
for k,o in overrides.items():
 if k in places:places[k].update(o)
excluded={'w320539892','w533807080','w95197572','a271017906'}
population=sorted(k for k in reg if k not in excluded and places[k].get('img'))
assert len(population)==64078,len(population)
assert not set(population)&{r['id'] for r in read(R/'photo-final-v1/manifest.json')['photos']}
assert collections.Counter(reg[k] for k in population)=={'classique':31928,'remarquable':28697,'exceptionnelle':3453}
rows=[]
for i,k in enumerate(random.Random(SEED).sample(population,200),1):
 p=places[k];ref=p['img']
 rows.append({'numero':i,'id':k,'nom':p.get('n',''),'famille':p.get('c',''),'rarete':reg[k],'latitude':p.get('lat',''),'longitude':p.get('lon',''),'reference_originale':ref,'fichier':'','licence':'','auteur':'','largeur_px':'','hauteur_px':'','source_commons':'','photo_url':'','vignette':'','erreur_vignette':'','verdict':'','motif':'','commentaire':''})
out=R/'review';out.mkdir(exist_ok=True);(out/'vignettes').mkdir(exist_ok=True)
save(out/'tirage.json',{'seed':SEED,'population':len(population),'population_sha256':hashlib.sha256('\n'.join(population).encode()).hexdigest(),'snapshot':REF,'method':'random.Random(seed).sample(sorted(canonical_ids),200), without replacement','selected_ids':[r['id'] for r in rows],'rarities':dict(collections.Counter(r['rarete'] for r in rows)),'families':dict(collections.Counter(r['famille'] for r in rows))})
print('SAMPLE',json.dumps(read(out/'tirage.json'),ensure_ascii=False),flush=True)
def get(url,limit):
 host=urllib.parse.urlsplit(url).hostname
 assert host in ('commons.wikimedia.org','upload.wikimedia.org','thumb.wikimedia.org'),host
 for attempt in range(3):
  try:
   time.sleep(1.0)
   with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':UA}),timeout=40) as resp:
    assert urllib.parse.urlsplit(resp.geturl()).hostname in ('commons.wikimedia.org','upload.wikimedia.org','thumb.wikimedia.org')
    data=resp.read(limit+1)
   assert len(data)<=limit
   return data
  except urllib.error.HTTPError as e:
   if e.code not in (429,503) or attempt==2:raise
   retry=e.headers.get('Retry-After','60');delay=max(60,int(retry)) if retry.isdigit() else 60
   if delay>180:raise
   time.sleep(delay)
  except (TimeoutError,urllib.error.URLError):
   if attempt==2:raise
   time.sleep(10)
def filename(value):
 # Match the app's exact existing-file lookup normalization.
 if not isinstance(value,str):raise ValueError('Référence non textuelle')
 v=re.sub(r'^File:','',value,flags=re.I).strip().replace('_',' ')
 if not v:raise ValueError('Référence vide')
 return 'File:'+v
def plain(s):return ' '.join(html.unescape(re.sub(r'<[^>]+>',' ',str(s))).split())
def norm(s):return s.replace('_',' ').strip()
def grid(rows,part):
 name=f'anciennes-photos-{part:02d}'
 with (out/(name+'-grille-controle.csv')).open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows)
 sheet(rows,out/(name+'-planche.jpg'),f'CIMES — anciennes références {rows[0]["numero"]:03d} à {rows[-1]["numero"]:03d}')
for part in range(4):
 batch=rows[part*50:(part+1)*50]
 bytitle={}
 for r in batch:
  try:bytitle.setdefault(filename(r['reference_originale']),[]).append(r)
  except Exception as e:r['erreur_vignette']=str(e)
 # Explicit titles only. No search, category, nearby or alternative image.
 try:
  titles=list(bytitle)
  for start in range(0,len(titles),20):
   group=titles[start:start+20]
   params={'action':'query','titles':'|'.join(group),'redirects':'1','prop':'imageinfo','iiprop':'url|size|mime|extmetadata','iiurlwidth':'500','iiextmetadatafilter':'Artist|LicenseShortName','format':'json','formatversion':'2','maxlag':'5'}
   data=json.loads(get('https://commons.wikimedia.org/w/api.php?'+urllib.parse.urlencode(params),12_000_000))
   if 'error' in data:raise RuntimeError(str(data['error']))
   q=data['query'];mapping={norm(d['from']):norm(d['to']) for d in q.get('normalized',[])+q.get('redirects',[])}
   pages={norm(p['title']):p for p in q['pages']}
   for t in group:
    key=norm(t)
    for _ in range(10):
     if key not in mapping or mapping[key]==key:break
     key=mapping[key]
    p=pages.get(key,{})
    ii=(p.get('imageinfo') or [{}])[0]
    for r in bytitle[t]:
     md=ii.get('extmetadata',{})
     r.update(fichier=p.get('title',t).removeprefix('File:'),licence=md.get('LicenseShortName',{}).get('value',''),auteur=plain(md.get('Artist',{}).get('value','')),largeur_px=ii.get('width',''),hauteur_px=ii.get('height',''),source_commons=ii.get('descriptionurl',''),photo_url=ii.get('thumburl') or ii.get('url',''))
     if not r['photo_url']:r['erreur_vignette']='Fichier référencé introuvable'
 except Exception as e:
  for r in batch:
   if not r['photo_url'] and not r['erreur_vignette']:r['erreur_vignette']='Métadonnées indisponibles : '+str(e)
 paused=False
 for r in batch:
  if r['photo_url']:
   try:
    if paused:raise RuntimeError('Suspendu après limitation Wikimedia')
    raw=get(r['photo_url'],20_000_000)
    im=ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert('RGB');im.thumbnail((680,500))
    path=out/'vignettes'/f'{r["numero"]:03d}.jpg';im.save(path,quality=92);r['vignette']=str(path.relative_to(out))
   except Exception as e:
    r['erreur_vignette']=str(e)
    if getattr(e,'code',None) in (429,503):paused=True
  print(r['numero'],r['id'],r['vignette'] or r['erreur_vignette'],flush=True)
 grid(batch,part+1)
save(out/'bilan.json',{'population':len(population),'selected':len(rows),'rendered':sum(bool(r['vignette']) for r in rows),'missing':[r['numero'] for r in rows if not r['vignette']],'new_search':False,'catalogue_modified':False})
(out/'README.txt').write_text('CIMES — sondage de 200 anciennes références sur 64 078.\n4 planches de 50 ; renseigner verdict (correct / incorrect / incertain), motif et commentaire uniquement.\nEn cas de doute ou de vignette absente : incertain, jamais de remplacement dans le tirage.\nSi plus de 10 incorrectes sur les 200, discuter avant toute autre action. Rapporter séparément les incertaines.\nAucun changement des données de production, aucune recherche de nouvelle photo.\n',encoding='utf-8')
print('BILAN',read(out/'bilan.json'),flush=True)
