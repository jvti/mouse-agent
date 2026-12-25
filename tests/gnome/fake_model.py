import json,http.server,sys
P='این بند شمارهٔ %d از جواب کامل است و باید تا آخر دیده شود.'
LONG='## گزارش\n**خلاصه** آماده است.\n'+'\n'.join('- '+P%i for i in range(1,31))+'\nپایان گزارش'
drops=[0]; seen=[]
def msg(c='',calls=None):
    m={'role':'assistant','content':c}
    if calls: m['tool_calls']=[{'id':f'c{i}','type':'function','function':{'name':n,'arguments':json.dumps(a)}} for i,(n,a) in enumerate(calls)]
    return m
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def out(self,code,body,t='application/json'):
        b=body.encode(); self.send_response(code); self.send_header('Content-Type',t); self.send_header('Content-Length',str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self.out(200,'{"models":[]}')
    def do_POST(self):
        q=json.loads(self.rfile.read(int(self.headers['Content-Length']))); ms=q['messages']; tools='tools' in q
        users=[m['content'] if isinstance(m['content'],str) else str(m['content']) for m in ms if m['role']=='user']; last=users[-1] if users else ''
        seen.append(last[:400]); pass
        did=ms[-1]['role']=='tool'
        if 'قطعی' in last and drops[0]<2 and (did or not tools):
            drops[0]+=1; self.connection.close(); return
        if 'ممنوع' in last: return self.out(403,'<!DOCTYPE html><title>Error 403 (Forbidden)</title>','text/html')
        if not tools:
            r=msg('TASK: گزارش بگیر\nبعد شماره‌ها را نشان بده\nVOICE: off') if 'گزارش' in last else msg('TASK: کار قطعی را انجام بده\nVOICE: off') if 'قطعی' in last else msg(LONG+'\nVOICE: off')
        elif did: r=msg(LONG+'\nVOICE: off') if 'گزارش' in last else msg('با وجود قطعی انجام شد.\nVOICE: off')
        else: r=msg('',[('run_command',{'command':'seq 1 60','show':True,'ask':'شماره‌ها رو نشون بدم؟'})])
        self.out(200,json.dumps({'choices':[{'message':r,'finish_reason':'tool_calls' if 'tool_calls' in r else 'stop'}],'usage':{'completion_tokens':5}}))
http.server.ThreadingHTTPServer(('127.0.0.2',18099),H).serve_forever()
