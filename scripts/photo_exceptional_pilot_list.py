import csv,json,pathlib,collections,hashlib,time,urllib.request,urllib.parse
R=pathlib.Path('.')
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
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
excluded={'w320539892','w533807080','w95197572','a271017906','a79361166'}
hold={'w127116066','n5570782425'}
approved={r['id'] for r in read(R/'photo-final-v1/manifest.json')['photos']}
base=[k for k in reg if k not in excluded|hold and places[k].get('img')]
fields=collections.Counter(k for id in base for k in places[id])
widthfields=[k for k in fields if any(x in k.lower() for x in ('width','largeur','dimension','taille','size'))]
missing=[k for k,v in reg.items() if v=='exceptionnelle' and k not in excluded and k not in approved and (not places[k].get('img') or k in hold)]
assert len(missing)==74,(len(missing),missing)
out=R/'delivery';out.mkdir(exist_ok=True)
rows=[]
for k in sorted(missing,key=lambda k:(places[k].get('c',''),places[k].get('n',''),k)):
 p=places[k];rows.append({'id':k,'nom':p.get('n',''),'categorie':p.get('c',''),'latitude':p.get('lat',''),'longitude':p.get('lon',''),'commune':'','code_insee':'','departement':'','statut':'sans photo','source_candidature':'','licence':'','auteur':'','contact_officiel':'','verdict':'','commentaire':''})
def save():
 with (out/'CIMES-74-exceptionnelles-sans-photo.csv').open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows)
 (out/'liste.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
 (out/'bilan.json').write_text(json.dumps({'exceptionnelles_sans_photo':len(rows),'anciennes_references_restantes':len(base),'champs_catalogue':dict(fields),'champs_dimensions_possibles':widthfields,'communes_identifiees':sum(bool(r['commune']) for r in rows),'familles':dict(collections.Counter(r['categorie'] for r in rows)),'no_catalogue_change':True},ensure_ascii=False,indent=2))
save()
# Commune by exact public place coordinates, no private user location or photo discovery.
failures=0
for r in rows:
 if failures>=3:
  r["commentaire"]="Commune à résoudre : service indisponible"
  continue
 try:
  params={'lat':r['latitude'],'lon':r['longitude'],'fields':'nom,code,departement'}
  url='https://geo.api.gouv.fr/communes?'+urllib.parse.urlencode(params)
  req=urllib.request.Request(url,headers={'User-Agent':'CIMES catalogue audit (https://github.com/AntoineRnd/cimes-donnees)'})
  with urllib.request.urlopen(req,timeout=5) as response:data=json.load(response)
  r['commune']=' / '.join(str(x['nom']) for x in data)
  r['code_insee']=' / '.join(str(x['code']) for x in data)
  r['departement']=' / '.join(dict.fromkeys(str(x.get('departement',{}).get('nom','')) for x in data))
  failures=0
  if not data:r['commentaire']='Commune non résolue (limite ou hors France à vérifier)'
 except Exception as e:
  failures+=1;r["commentaire"]="Commune non résolue : "+str(e)
 print(r['id'],r['nom'],r['commune'],flush=True)
 time.sleep(.2)
save()
print((out/'bilan.json').read_text(),flush=True)
