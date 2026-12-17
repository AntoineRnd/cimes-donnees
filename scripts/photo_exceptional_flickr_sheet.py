import csv,json,io,pathlib,urllib.request,urllib.parse,time
from PIL import Image,ImageOps,ImageDraw,ImageFont
out=pathlib.Path('delivery');out.mkdir(exist_ok=True)
from pathlib import Path
rows=[
 {'numero':1,'id':'n35308286','nom':'Pic du Canigou','fichier':'Le massif du Canigou au Printemps (Pyrénées-Orientales)','auteur':'Jean-Pierre Dalbéra','source':'https://www.flickr.com/photos/dalbera/26206834051','photo_url':'https://live.staticflickr.com/1638/26206834051_1b8c8fa9bc_b.jpg','licence':'CC BY 2.0','licence_url':'https://creativecommons.org/licenses/by/2.0/','note':'Le titre identifie le massif, vérifier le pic lui-même.'},
 {'numero':2,'id':'n35308286','nom':'Pic du Canigou','fichier':'Panorama canigou','auteur':'maxime raynal (Amanclos)','source':'https://www.flickr.com/photos/amanclos/16360259968/in/album-72157642251253163','photo_url':'https://live.staticflickr.com/7395/16360259968_81de497a86_b.jpg','licence':'CC BY 2.0','licence_url':'https://creativecommons.org/licenses/by/2.0/','note':'Panorama, vérifier visibilité et centrage du pic.'},
 {'numero':3,'id':'n35308286','nom':'Pic du Canigou','fichier':'Le Canigou','auteur':'maxime raynal (Amanclos)','source':'https://www.flickr.com/photos/amanclos/16490248862/in/album-72157642251253163','photo_url':'https://live.staticflickr.com/7299/16490248862_cb64537a69.jpg','licence':'CC BY 2.0','licence_url':'https://creativecommons.org/licenses/by/2.0/','note':'Vue depuis Port-la-Nouvelle : vérifier que le sommet est reconnaissable.'}
]
font='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf';bold='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
def f(sz,b=False):return ImageFont.truetype(bold if b else font,sz)
W=1800;H=630;sheet=Image.new('RGB',(W,H),'#f5f4ed');d=ImageDraw.Draw(sheet);d.text((24,20),'CIMES — Pic du Canigou / 3 candidates Flickr à contrôler',fill='#173f37',font=f(30,True))
for i,r in enumerate(rows):
 x=20+i*590;y=75;d.rectangle((x,y,x+570,H-20),fill='white')
 d.text((x+10,y+10),str(i+1)+' · Pic du Canigou',font=f(23,True),fill='#173f37')
 r.update(largeur_px='',hauteur_px='',vignette='',erreur='',verdict='',motif='',commentaire='')
 try:
  assert urllib.parse.urlsplit(r['photo_url']).hostname=='live.staticflickr.com'
  req=urllib.request.Request(r['photo_url'],headers={'User-Agent':'CIMES bounded photo audit (https://github.com/AntoineRnd/cimes-donnees)'})
  with urllib.request.urlopen(req,timeout=25) as response:raw=response.read(12_000_001)
  assert len(raw)<=12_000_000
  im=ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert('RGB');r['largeur_px'],r['hauteur_px']=im.size
  im.thumbnail((550,345));name=f'candidate-{i+1}.jpg';im.save(out/name,quality=93);r['vignette']=name;sheet.paste(im,(x+(570-im.width)//2,y+49+(345-im.height)//2))
 except Exception as e:
  r['erreur']=str(e);d.text((x+20,y+180),'Vignette indisponible',fill='#a22222',font=f(20,True))
 # All attributions and title visible. No cropping; resized preview.
 import textwrap
 top=y+401
 for line in textwrap.wrap(r['fichier'],width=47)[:2]:
  d.text((x+10,top),line,fill='#173f37',font=f(16));top+=21
 d.text((x+10,y+448),r['auteur'],font=f(17),fill='#173f37')
 d.text((x+10,y+474),r['licence']+' · '+str(r['largeur_px'])+' × '+str(r['hauteur_px']),font=f(17),fill='#173f37')
 d.text((x+10,y+500),'Source et licence : grille CSV',font=f(15),fill='#173f37')
 time.sleep(.5)
sheet.save(out/'CIMES-Canigou-planche-Flickr.jpg',quality=93,subsampling=0)
with (out/'CIMES-Canigou-grille-CLAUDE.csv').open('w',encoding='utf-8-sig',newline='') as file:
 w=csv.DictWriter(file,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows)
(out/'bilan.json').write_text(json.dumps({'candidates':len(rows),'rendered':sum(bool(r['vignette']) for r in rows),'approved':0,'rights_verified_on_source':'2026-12-17','no_catalogue_change':True},ensure_ascii=False,indent=2))
