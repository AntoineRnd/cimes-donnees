import json,math,hashlib,re,collections,sys
CORRIGE=len(sys.argv)>1 and sys.argv[1]=="corrige"
P=json.load(open('catalogue-national.json'))
T2B={"phare":3,"dune":3,"cap":2,"plage":1,"port":.5,"musee":1.5,"hotel_particulier":1.5,"manoir":1.5,"chateau":3,"sculpture":.5,"art_urbain":1,"place":.5,"memorial":0,"culte":.5}
BASE={"chateau":3,"fort":3,"cascade":3,"grotte":2,"belvedere":2,"lac":1.5,"ruines":1.5,"arbre":1,"reserve":1.5,"tour":1.5,"porte":1.5,"col":1.5,"site":1,"parc":1,"curiosite":1,"source":.5,"fontaine":.5,"pont":1,"monument":.5,"eglise":.5,"chapelle":.5,"temple":.5,"synagogue":1,"mosquee":.5}
GR=re.compile(r"^(cathédrale|basilique|abbatiale|primatiale|collégiale|abbaye)\b",re.I)
def base(e):
    c,t2=e['c'],e.get('t2')
    if CORRIGE:
        if t2 in("dune","cap"): return T2B[t2]                                   # Dune du Pilat
        if t2=="memorial" and c not in("monument","curiosite","site"): t2=None    # Tour Eiffel
        if GR.match(e['n']) and (c in("eglise","chapelle","temple") or t2=="culte"): return 1.5  # cathédrales, basiliques, abbayes
    if c in("lavoir","calvaire","oratoire","moulin"): return 0
    if c=="sommet":
        ele=e.get('ele') or 0;return 3 if ele>=2500 else 2 if ele>=1500 else 1 if ele>=800 else .5
    if t2 in T2B: return T2B[t2]
    return BASE.get(c,1)
def bonus(e):
    b=1.5 if e.get('mh')==2 else .75 if e.get('mh')==1 else .5 if e.get('mho') else 0
    return b+min(2,.5*math.log2(1+(e.get('sl') or 0)))
TYPES=r"(ch[âa]teau|manoir|logis|tour|donjon|[ée]glise|chapelle|moulin|ruines?|vestiges?|fort|forteresse|grotte|lac|[ée]tang|cascade|source|fontaine|lavoir|croix|calvaire|oratoire|pont|phare|port|plage|dune|cap|belv[ée]d[èe]re|point de vue|sommet|col|monument|statue|mus[ée]e|place|parc|jardin|square|halle|porte|rempart|enceinte|motte castrale|maison forte|abbaye|prieur[ée]|ch[âa]teau fort)"
GEN=re.compile(r"^(l'|le |la |les )?((ancien|ancienne|anciens|vieux|vieille|grand|grande|petit|petite|haut|bas|nouveau|nouvelle) )?"+TYPES+r"( (fort|f[ée]odal|m[ée]di[ée]val|seigneurial|du bourg|du village|vieux|neuf|haut|bas|ruin[ée]e?))?$",re.I)
for e in P: e['sc']=round(base(e)+bonus(e),3);e['gen']=bool(GEN.match(e['n'].strip()))
key=lambda e:(e['sc'],e.get('sl') or 0,e.get('ele') or 0,e.get('ha') or 0,int(hashlib.md5(e['id'].encode()).hexdigest()[:8],16))
P.sort(key=key,reverse=True);n=len(P);NE,NR=int(n*.05),int(n*.20)
ids={x['id'] for x in [e for e in P if not e['gen'] and e['sc']>=4.25][:NE]}
rids={x['id'] for x in [e for e in P if e['id'] not in ids and e['sc']>=2.0][:NR]}
L=["classique","remarquable","exceptionnelle"]
for e in P: e['t']=2 if e['id'] in ids else 1 if e['id'] in rids else 0
c=collections.Counter(e['t'] for e in P)
rep={L[k]:{"lieux":c[k],"pct":round(100*c[k]/n,2)} for k in (2,1,0)}
R=collections.defaultdict(collections.Counter)
for e in P: R[e['reg']][e['t']]+=1
reg={r:{"exceptionnelle_pct":round(100*cc[2]/sum(cc.values()),1),"remarquable_pct":round(100*cc[1]/sum(cc.values()),1),"lieux":sum(cc.values())} for r,cc in sorted(R.items())}
TEM=["Tour Eiffel","Dune du Pilat","Cathédrale Notre-Dame de Paris","Cathédrale Notre-Dame de Chartres","Cathédrale Notre-Dame de Reims","Cathédrale Notre-Dame de Strasbourg","Basilique du Sacré-Cœur","Château de Chambord","Pont du Gard","Cité de Carcassonne","Palais des Papes","Ancien Château"]
tem={}
for e in P:
    if e['n'] in TEM and e['n'] not in tem: tem[e['n']]=L[e['t']]
suffix="corrigee" if CORRIGE else "definitive"
print(suffix,rep);print({k:tem.get(k,"absent") for k in TEM})
gr=[e for e in P if GR.match(e['n']) and (e['c'] in("eglise","chapelle","temple") or e.get('t2')=="culte")]
print("grands édifices religieux",collections.Counter(L[e['t']] for e in gr))
print("acc ? parmi exceptionnelles",sum(1 for e in P if e['t']==2 and e.get('acc')=='?'))
json.dump({e['id']:L[e['t']] for e in P},open(f'rarete-par-lieu-{suffix}.json','w'),separators=(",",":"))
json.dump({"version":"2026-12-10","statut":suffix,
 "decision":"Plancher exceptionnel 4,25 ; plancher remarquable 2,0 ; rareté indépendante de l'accès physique ; noms génériques jamais exceptionnels ; lieux sans nom toujours classiques (illustration générique, hors albums thématiques) ; aucune promotion pour remplir un quota ; pas de bonus photo.",
 "corrections_de_score":(["t2 dune/cap prioritaire sur la catégorie sommet","t2 memorial ignoré hors monument/curiosité/site","cathédrales, basiliques, abbatiales, collégiales, abbayes : base 1,5"] if CORRIGE else []),
 "methode":{"score":"base du type + bonus monument historique (classé 1,5 / inscrit 0,75 / autre 0,5) + min(2 ; 0,5·log2(1 + articles Wikipédia))","classement":"national, par score puis articles Wikipédia, altitude, surface, puis md5(id)","quotas_max":{"exceptionnelle":"5 %","remarquable":"20 %"},"planchers":{"exceptionnelle":4.25,"remarquable":2.0},"noms_generiques":"au plus remarquable"},
 "lieux_nommes":n,"lieux_sans_nom":{"nombre":3558,"rarete":"classique"},"repartition":rep,"temoins":tem,"par_region":reg},open(f'rarete-nationale-{suffix}.json','w'),ensure_ascii=False,indent=1)
