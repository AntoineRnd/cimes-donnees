"""Append reviewed pilot records to the frozen V1 catalogue and registry, never rerank old IDs."""
import collections, hashlib, json, math, pathlib
import h3
root=pathlib.Path('.')
def read(p):return json.loads(p.read_text())
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,separators=(',',':'))+'\n')
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def shard(k):
    h=2166136261
    for ch in k:h=((h^ord(ch))*16777619)&0xffffffff
    return f'{h&255:02x}'
base=root/'atlas-v1-delivery'
delta=read(base/'urban-additions.json')
assert delta['base']=='f286448a96c1d44420cbfac1b6139e38d3b81b06' and delta['sourceRun']==50365062902
manifest=read(base/'manifest.json')
old_digest='82263f089ca04965e8cf092278ecbea5b08501736d07af08c996f66aa1beb1c1'
assert manifest['raritySha256']==old_digest
names=('classique','remarquable','exceptionnelle')
parts={f.stem:read(f) for f in (base/'shards').glob('*.json')}
assert len(parts)==256
old={k:names[v] for data in parts.values() for k,v in data.items()}
assert len(old)==181727 and digest(old)==old_digest
aliases=read(base/'aliases.json');overrides=read(base/'canonical-overrides.json')
assert digest(aliases)==manifest['aliasSha256'] and digest(overrides)==manifest['overrideSha256']
places={}
for f in root.glob('enrichi/*/lieux/*.json'):
    if f.name=='index.json':continue
    for p in read(f)['elements']:places.setdefault(p['id'],p)
assert places
rows=delta['places'];assert len(rows)==29
assert len({r['place']['id'] for r in rows})==29
assert collections.Counter(r['city'] for r in rows)=={'Paris':21,'Lyon':1,'Marseille':3,'Grenoble':4}
# Apply the national minimum by category without re-ranking existing cards. If the
# protected existing registry is already above the 2.5% monument minimum, no fill is due.
subtypes={'phare','dune','cap','plage','port','musee','hotel_particulier','manoir','chateau','sculpture','art_urbain','place','memorial'}
def cat(p):
    c=p.get('c');t=p.get('t2')
    return t if t in subtypes and not(t=='memorial' and c not in ('monument','curiosite','site')) else c
monuments=[i for i in old if i in places and cat(places[i])=='monument']
monuments_new=[r for r in rows if cat(r['place'])=='monument']
old_ex=sum(old[i]=='exceptionnelle' for i in monuments)
target=math.ceil((len(monuments)+len(monuments_new))*.025)
print('CATEGORY_MINIMUM',len(monuments),old_ex,target,flush=True)
# Compare against the frozen catalogue's historical language counts. Keep all
# existing tiers; rank new monuments conservatively, counting every old monument
# with the same or higher score (even if it would fail a French-Wikipedia gate).
def historic_upper(p):
    mh=1.5 if p.get('mh')==2 else .75 if p.get('mh')==1 or p.get('mho') else 0
    return round(.5+mh+min(3,.5*math.log2(1+max(0,int(p.get('sl') or 0)))),3)
review=[]
for row in monuments_new:
    if row['score']<3:continue
    existing_at_or_above=sum(historic_upper(places[i])>=row['score'] for i in monuments)
    new_at_or_above=sum(r['score']>=row['score'] for r in monuments_new)
    rank=existing_at_or_above+new_at_or_above
    if row['score']>=4.25 or (rank<=target and 'frwiki' in row['wikipedia_sites']):
        row['rarity']='exceptionnelle'
    review.append({'id':row['place']['id'],'score':row['score'],'conservativeRank':rank,'rarity':row['rarity']})
print('MONUMENT_REVIEW',json.dumps(review),flush=True)
write(base/'urban-additions.json',delta)
region={'Paris':'ile-de-france','Lyon':'rhone-alpes','Grenoble':'rhone-alpes','Marseille':'provence-alpes-cote-d-azur'}
pending=collections.defaultdict(list);registry=dict(old)
for row in rows:
    p=row['place'];i=p['id'];assert i not in places and i not in registry and i not in aliases and i not in overrides
    assert row['rarity'] in names and p['n'] and math.isfinite(p['lat']) and math.isfinite(p['lon'])
    if row['rule']!='fontaines':assert p.get('mh') in (1,2) and row['ref_mhs'].startswith('PA')
    assert all(not(p.get('wd') and p['wd']==q.get('wd')) for q in places.values()),('Duplicate QID',i)
    tile=h3.latlng_to_cell(p['lat'],p['lon'],5);pending[region[row['city']]].append((tile,p))
    registry[i]=row['rarity'];parts[shard(i)][i]=names.index(row['rarity']);places[i]=p
for reg,items in pending.items():
    folder=root/'enrichi'/reg/'lieux';idx=read(folder/'index.json');assert idx['tuile_res']==5
    counter=collections.Counter()
    for tile,p in items:
        f=folder/(tile+'.json');data=read(f) if f.exists() else {'elements':[]}
        assert not any(q['id']==p['id'] for q in data['elements'])
        data['elements'].append(p);write(f,data)
        if tile not in idx['tuiles']:idx['tuiles'].append(tile)
        counter[p['f']+'/'+p['c']]+=1
    idx['version']='2026-12-18-patrimoine-v1';idx['total']+=len(items);idx['tuiles'].sort()
    for k,n in counter.items():idx['par_type'][k]=idx['par_type'].get(k,0)+n
    assert sum(len(read(folder/(t+'.json'))['elements']) for t in idx['tuiles'])==idx['total']
    write(folder/'index.json',idx)
for k in set(shard(r['place']['id']) for r in rows):
    write(base/'shards'/(k+'.json'),parts[k]);manifest['shards'][k]={'count':len(parts[k]),'sha256':digest(parts[k])}
assert len(registry)==181756 and all(registry[i]==v for i,v in old.items())
manifest['raritySha256']=digest(registry);manifest['counts']=dict(collections.Counter(registry.values()))
manifest['urbanDelta']={'base':delta['base'],'sourceRun':delta['sourceRun'],'added':29,'excluded':7,'previousRaritiesPreserved':len(old),'catalogueVersion':'2026-12-18-patrimoine-v1','categoryMinimum':{'existingMonuments':len(monuments),'existingExceptional':old_ex,'target':target,'rankMethod':'historical catalogue upper bound, no old reranking','review':review}}
write(base/'manifest.json',manifest)
rebuilt={k:names[v] for f in (base/'shards').glob('*.json') for k,v in read(f).items()}
assert registry==rebuilt
print('URBAN_DELIVERY',json.dumps({'added':29,'preserved':len(old),'digest':manifest['raritySha256'],'counts':manifest['counts'],'cities':dict(collections.Counter(r['city'] for r in rows))}),flush=True)
