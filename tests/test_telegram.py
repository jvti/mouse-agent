"""telegram_open_chat against a drawn Telegram window, read by the real OCR."""
import sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"daemon"))
import apps, registry, cairo, gi
from types import SimpleNamespace
gi.require_version('Pango','1.0');gi.require_version('PangoCairo','1.0')
from gi.repository import Pango,PangoCairo
from PIL import Image
N='نیلوفر رحمانی'; E='Niloufar Rahmani'
class Desk:
    # rows(query) -> [(title, message, heading?)]; row i is at 120+62*i in the window
    def __init__(s,rows,scale=1,rtl=False,pinned=None): s.rows=rows;s.scale=scale;s.rtl=rtl;s.q='';s.open=None;s.log=[];s.clicked=[];s.pinned=pinned
    def sleep(s,t):pass
    def full_to_stage(s,x,y): return x/s.scale,y/s.scale
    def key(s,combo,times=1):
        s.log.append(('key',combo))
        if combo=='Escape': s.open=None
    def type(s,text): s.q=text
    def click_stage(s,x,y,b,c):
        i=int((y-50-60)//62); r=s.rows(s.q); s.clicked.append(r[i][0]); s.open=r[i][0]
    def capture(s):
        W,H=1400,900;k=s.scale
        su=cairo.ImageSurface(cairo.FORMAT_RGB24,int(W*k),int(H*k));c=cairo.Context(su);c.scale(k,k)
        c.set_source_rgb(.09,.13,.17);c.paint()
        def t(x,y,txt,z=10,b=''):
            c.set_source_rgb(1,1,1);c.move_to(x,y);l=PangoCairo.create_layout(c);l.set_font_description(Pango.FontDescription(f'Sans {b} {z}'));l.set_text(txt,-1);PangoCairo.show_layout(c,l)
        L=850 if s.rtl else 100; R=130 if s.rtl else 480
        t(L+60,62,s.q or 'Search')
        for i,(a,m) in enumerate(s.rows(s.q)):
            y=50+60+62*i; t(L+80,y+8,a,10,'Bold'); m and t(L+80,y+31,m)
        if s.open:
            t(R,58,s.open,10,'Bold'); t(R,78,'last seen recently',9)
            if s.pinned: t(R,104,'Pinned message',9); t(R,122,s.pinned,9)
        su.flush();s.full=Image.frombytes('RGB',(su.get_width(),su.get_height()),bytes(su.get_data()),'raw','BGRX',su.get_stride())
class Acc:
    def windows(s): return [dict(id='7',title='Telegram',app='org.telegram.desktop',focused=True,frame=[100,50,1100,800])]
    def activate(s,i): pass
apps.open_app=None  # nothing may start here
Tool=registry.Registry(Path(__file__).resolve().parents[1]/"daemon"/"plugins").tools['telegram_open_chat']
tool=lambda d: Tool(SimpleNamespace(desktop=d,accessibility=Acc()))
mention=[('علی رضایی','دیروز نیلوفر رحمانی رو دیدم'),('گروه دانشگاه',N),('مینا',N+': سلام')]
def saved_en(q): return [(E,'salam khubi?')] if E.lower().startswith(q.lower()) else mention if q==N else []
def other_sp(q): return [('Niloufar Rahmanian','hi'),('Niloufar Ahmadi','ok')] if q=='Niloufar' else mention if q==N else []
def fa(q): return [(N,'سلام خوبی؟'),('علی رضایی','باشه')]
def mixed(q): return [mention[0],(N,'سلام')]
def only(q): return mention if q==N else []
def glob(q): return [('Global search results',''),(E,'@someone')] if q in(E,'Niloufar') else []
cases=[('fa',fa,{},N),('fa 1.5',fa,dict(scale=1.5),N),('fa rtl',fa,dict(rtl=True),N),('mention above real',mixed,{},N),
 ('SAVED IN ENGLISH',saved_en,{},E),('saved 1.5',saved_en,dict(scale=1.5),E),('other spelling',other_sp,{},'Niloufar Rahmanian'),('only mentioned',only,{},None),('stranger',glob,{},None)]
for label,rows,kw,want in cases:
    d=Desk(rows,**kw); r=tool(d).run({'name':N,'spellings':[E]})
    print(label,'| clicked',d.clicked,'|',r[:230]); assert d.clicked==([want] if want else []) and r.startswith('Opened')==bool(want) and ('key','Return') not in d.log,label
class Stuck(Desk):  # the click lands but the chat doesn't open
    def click_stage(s,*a): s.clicked.append('?')
d=Stuck(fa); r=tool(d).run({'name':N,'spellings':[E]})
print('stuck |',r); assert r.startswith('Error: clicked') and "don't click around" in r and "didn't open" in r
print('ALL OK')
