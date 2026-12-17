import json,pathlib,collections,hashlib,urllib.parse,urllib.request,io,time,re
from PIL import Image,ImageOps
R=pathlib.Path('.')
def read(p):return json.loads(p.read_text())
manifest=read(R/'photo-final-v1/manifest.json')
data=read(R/'photo-final-v1/compact.json')
dec=read(R/'photo-final-v1/decisions.json')
photos=manifest['photos'];ids={r['id'] for r in photos};assert len(ids)==len(photos)==len(data['entries'])==1762
assert all(r['validation']=='correct' for r in photos)
assert all(not re.search(r'\b(?:NC|ND)\b',r['licence'],re.I) and r['auteur'] and r['source_commons'] and r['license_url'] for r in photos)
assert ids=={r[0] for r in data['entries']} and not ids&set(data['noPhoto'])
assert len(dec['decisions'])==191
assert collections.Counter(r['verdict'] for r in dec['decisions'] if r['grille'].startswith('lacs'))=={'correct':137,'incorrect':2,'incertain':36}
assert hashlib.sha256((R/'rarity-frozen-v1.json').read_bytes()).hexdigest()=="6ac6fb55395d3ad23cd529bc448fe12dfcec8fdd34c1a7e431c67b8f45ab2db4"
tiers=('classique','remarquable','exceptionnelle')
reg={k:tiers[v] if type(v)==int else v for k,v in read(R/'rarity-frozen-v1.json').items()}
assert all(reg[r['id']]==r['rarete'] for r in photos)
root=R/'reference';aliases=read(root/'atlas-v1-delivery/aliases.json');overrides=read(root/'atlas-v1-delivery/canonical-overrides.json');places={}
for f in sorted((root/'enrichi').glob('*/lieux/*.json')):
 if f.name=='index.json':continue
 for r in read(f)['elements']:
  k=str(r['id'])
  if k not in aliases:places.setdefault(k,r)
for k,o in overrides.items():
 if k in places:places[k].update(o)
assert set(reg)<=set(places)
excluded={'w320539892','w533807080','w95197572','a271017906'}
coverage={}
for label in tiers:
 available={k for k,v in reg.items() if v==label and k not in excluded}
 before={k for k in available if places[k].get('img')}
 after=before|(ids&available)
 coverage[label]={'places':len(available),'before':len(before),'after':len(after),'added':len(after-before)}
out=R/'delivery';out.mkdir(exist_ok=True)
(out/'coverage.json').write_text(json.dumps({'coverage':coverage,'excluded':sorted(excluded),'approved':len(ids)},ensure_ascii=False,indent=2))
print('FINAL_COVERAGE',json.dumps(coverage),flush=True)
# Download only three already approved originals (not a search). Cropped file is published with attribution.
for r in photos:
 if not r.get('recadrage'):continue
 u=urllib.parse.urlsplit(r['photo_url']);assert u.hostname=='upload.wikimedia.org'
 url=urllib.parse.urlunsplit((u.scheme,u.netloc,u.path,'',''))
 req=urllib.request.Request(url,headers={'User-Agent':'CIMES-PhotoAudit/8 (https://github.com/AntoineRnd/cimes-donnees; three approved center crops)'})
 for attempt in range(2):
  try:
   with urllib.request.urlopen(req,timeout=60) as resp:raw=resp.read(100_000_001)
   assert len(raw)<=100_000_000
   break
  except Exception:
   if attempt:raise
   time.sleep(60)
 img=ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert('RGB')
 assert img.size==(r['largeur_px'],r['hauteur_px']), (r['id'],img.size)
 crop=img.crop(tuple(r['recadrage']['source_rect_px']));assert crop.width==crop.height
 crop.thumbnail((960,960));crop.save(out/(r['id']+'.webp'),quality=88)
 print('CROP_OK',r['id'],crop.size,flush=True)
