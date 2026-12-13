"""Build a new, isolated set using schema-only files and human-readable notes."""
import sqlite3,hashlib,json,shutil,collections,sys
from pathlib import Path
R=Path(__file__).resolve().parent
D=R/'app/data'
sha=lambda f:hashlib.sha256(f.read_bytes()).hexdigest()
def j(x):return json.dumps(x,ensure_ascii=False)
def units(x):return len(x.encode('utf-16-le'))//2
def build(pilot):
    target=R/'pilot' if pilot else D
    target.mkdir(exist_ok=True)
    for name in ('kioku','reference_graph'):
        file=target/(name+'.sqlite')
        if file.exists():raise FileExistsError(file)
        shutil.copyfile(R/(name+'-empty.sqlite'),file)
    db=sqlite3.connect(target/'kioku.sqlite')
    g=sqlite3.connect(target/'reference_graph.sqlite')
    for con in (db,g):con.execute('pragma foreign_keys=on')
    lines=[]; topics={}; attrs={}; elements={}; episodes={}; links=[]
    def line(k,s):
        lines.append((len(lines)+1,k,s))
        return len(lines)
    raw=['pilot.txt'] if pilot else ['pilot.txt','main.txt']
    for src in raw:
        for s in (R/src).read_text(encoding='utf8').splitlines():
            if s.startswith('# '):
                topic=s[2:]; tid='F%02d'%(len(topics)+1)
                if topics:topics[prev]['end']=len(lines)
                prev=tid
                topics[tid]=dict(name=topic,line=line('heading',s),count=0)
            elif s.startswith('@ '):
                _,n,title=s.split(' ',2); ep='FIC'+n; count=0
                assert ep not in episodes
                episodes[ep]=title
                line('editorial','## 創作メモ ｜ '+title)
            elif s.startswith(': '):
                topics[tid]['count']+=1
                aid=tid+'-A%02d'%topics[tid]['count']
                attrs[aid]=(tid,topics[tid]['count'],s[2:])
            elif s.strip():
                code,text=s.split(' ',1)
                lab,note=text.split('|')
                kind=dict(e='experience',m='emotion',s='state',a='speech_act',r='reason',x='example',f='fact')[code[1]]
                count+=1
                stage=int(code[0]) or None
                key=f'{int(n)}.{count}'
                assert key not in elements
                elements[key]=dict(eid=ep+'-%02d'%count,episode=ep,attr=aid,kind=kind,label=lab,quote=note,stage=stage,line=line('speech',note))
    topics[tid]['end']=len(lines)
    assert len(elements)==(19 if pilot else 79)
    body=('\n'.join(t for _,_,t in lines)+'\n').encode()
    ref=hashlib.sha256(body).hexdigest()
    db.execute('insert into source_document values (1,?,?)',(ref,body))
    db.executemany('insert into source_lines values (?,?,?)',lines)
    colors=['#d15d4c','#8153ae','#255985','#317c71','#b34881','#886328','#2564b6']
    coords=[(310,280),(780,275),(1260,285),(1330,820),(270,820),(600,1250),(1030,1260)]
    headings={}
    for i,(t,item) in enumerate(topics.items()):
        name=item['name']; headings[name]=t
        db.execute('insert into topics values(?,?,?,?,?)',(t,name,name,item['line'],item['end']))
        g.execute('insert into graph_node values(?,?,?,?,?,?,?)',(t,'topic',name,*coords[i],colors[i],j(dict(note='創作',headingLine=item['line']))))
    for a,v in attrs.items():db.execute('insert into attributes values(?,?,?,?)',(a,*v))
    for ep,title in episodes.items():db.execute('insert into episodes values(?,?,?)',(ep,'体験',title))
    for i,e in enumerate(elements.values(),1):
        a=e['attr'];eid=e['eid'];note=e['quote'];n=e['line'];stage=e['stage']
        db.execute('insert into memory_elements values(?,?,?,?,?)',(eid,'fiction-20261213',a,e['kind'],e['label']))
        db.execute('insert into element_context values(?,?,?,?,?,?)',(eid,i,e['episode'],'体験内 '+str(stage) if stage else '補足・意向','event' if stage else 'unknown',stage))
        db.execute('insert into element_evidence values(?,?,?,?,?)',(eid,n,0,units(note),note))
        for t,x in topics.items():
            k=x['name']
            if k in note:g.execute('insert into graph_keyword values(?,?,?,?)',(t,n,note.index(k),k))
        terms=json.loads((R/'terms.json').read_text(encoding='utf8'))
        matches=sorted({k for k in terms if k in note},key=lambda k:(note.index(k),-len(k)))
        if not matches:matches=[note.rstrip('。').split('、')[0][:8]]
        last=-1
        for k in matches:
            if note.index(k)<last:continue
            last=note.index(k)+len(k)
            db.execute('insert or ignore into attribute_keywords values(?,?)',(a,k))
            db.execute('insert into attribute_evidence values(?,?,?,?)',(a,k,n,units(note[:note.index(k)])))
    for s in (R/'links.txt').read_text(encoding='utf8').splitlines():
        tag,*pairs=s.split()
        for pair in pairs:
            a,b=pair.split('-')
            if pilot and (a not in elements or b not in elements):continue
            links.append((elements[a]['eid'],elements[b]['eid'],tag))
    db.executemany('insert into memory_links values(?,?,?)',links)
    cfg=dict(sourceSha256=ref,sections=list(headings.items()),headingTopics=headings,demo={},routes=dict(main=[],detour=[]),bounds=dict(x=0,y=0,w=1620,h=1550))
    g.executemany('insert into graph_config values(?,?)',[(k,j(v)) for k,v in cfg.items()])
    for con in (db,g):
        con.commit()
        assert not con.execute('pragma foreign_key_check').fetchall() and con.execute('pragma integrity_check').fetchone()[0]=='ok'
        con.close()
    meta=dict(fiction=True,authorship='AIによる創作。発話原文と実際の出来事の記録を含まない。',elements=len(elements),attributes=len(attrs),episodes=len(episodes),topics=len(topics),relations=len(links),manifest={k:sha(R/k) for k in [*raw,'links.txt','references.json']},db=sha(target/'kioku.sqlite'),source=ref)
    (target/'fiction.json').write_text(j(meta),encoding='utf8')
    print(str(meta)[:158])
if __name__=='__main__':build(sys.argv[1]=='pilot')
