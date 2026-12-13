"""Export a deliberately narrow graph. Keep the inverse key separately for scoring."""
import sqlite3, hashlib, json, re
from collections import Counter, defaultdict
from pathlib import Path
from build import DB, OUT, HERE, sha, save, check, ro, read

DEST=OUT/'flow'
ALLOWED={'memory_elements':{'element_id','kind','label','attribute_id'},
         'attributes':{'attribute_id','topic_id','label'},'topics':{'topic_id','label'},
         'element_context':{'element_id','episode_id','stage'},
         'memory_links':{'src','dst','kind'},
         'element_relations':{'from_element_id','to_element_id','kind'}}
def key(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()[:24]

def role(label):
    # Fixed domain conventions. No episode, numbered key, or manually supplied start.
    if re.search('聞こえ.{0,10}(確認|確かめ)|音量.{0,5}確認|音声チェック',label):return 'sound'
    if re.search('(?:挨拶|配信|放送).{0,12}締め|配信を終え|配信を終了|別れの挨拶',label):return 'close'
    if '挨拶' in label and not re.search('終了|別れ|視聴者の',label):return 'hello'
    return 'normal'

def export(reverse=False, path=DB):
    db=ro(path)
    db.execute('pragma reverse_unordered_selects='+('on' if reverse else 'off'))
    seen=defaultdict(set)
    def policy(act,t,col,*args):
        if act==sqlite3.SQLITE_SELECT:return sqlite3.SQLITE_OK
        if act==sqlite3.SQLITE_READ and t in ALLOWED and col in ALLOWED[t]:
            seen[t].add(col)
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    db.set_authorizer(policy)
    try:
        db.execute('SELECT line_no FROM source_lines').fetchall()
    except sqlite3.DatabaseError:
        pass
    else:
        raise RuntimeError('column guard failed')
    records=list(db.execute('''SELECT m.element_id, m.label,m.kind,t.label,a.label,c.episode_id,c.stage
      FROM memory_elements m JOIN attributes a ON m.attribute_id=a.attribute_id
      JOIN topics t ON a.topic_id=t.topic_id JOIN element_context c ON c.element_id=m.element_id'''))
    relations=list(db.execute('SELECT src,dst,kind FROM memory_links'))
    relmap={'precedes':'先行','causes':'因果','motivates':'動機'}
    relations.extend((a,b,relmap[k]) for a,b,k in db.execute(
        'SELECT from_element_id,to_element_id,kind FROM element_relations'))
    db_count=len(list(db.execute('SELECT element_id FROM memory_elements')))
    db.close()
    ids={i:key(t,a,k,label) for i,label,k,t,a,_,_ in records}
    check(records and len(set(ids.values()))==len(records)==db_count,'missing context or opaque ID collision')
    groups=defaultdict(list)
    for i,_,_,_,_,e,_ in records:groups[e].append(ids[i])
    episode={e:key(*sorted(v)) for e,v in groups.items()}
    nodes=[dict(id=ids[i],core=key(t),attr=key(t,a),episode=episode[e],stage=s,role=role(label))
           for i,label,k,t,a,e,s in records]
    edges=[]
    disabled=Counter()
    for a,b,k in relations:
        src,dst=ids[a],ids[b]
        if k in {'具体化','補足','対比','同型'}:src,dst=sorted([src,dst])
        elif k not in {'先行','因果','動機'}:
            disabled[k]+=1
            continue
        edges.append((src,dst,k))
    data=dict(nodes=sorted(nodes,key=lambda x:x['id']),edges=sorted(set(edges)))
    meta={'allowed_columns':{t:sorted(cols) for t,cols in seen.items()},'removed':dict(disabled),
          'roles':dict(Counter(n['role'] for n in nodes)),'used':dict(Counter(k for _,_,k in edges)),
          'source_db_sha256':sha(path),'policy_negative_test':'denied'}
    return data,{v:k for k,v in ids.items()},meta

if __name__=='__main__':
    DEST.mkdir(exist_ok=True)
    check(sha(DB)==read(OUT/'audit.json')['copy_sha256'],'unexpected DB')
    graph,lookup,meta=export()
    rev,keys,_=export(True)
    check(graph==rev and lookup==keys,'row order leak')
    save(DEST/'graph.json',graph)
    save(DEST/'lookup_evaluation_only.json',dict(sorted(lookup.items())))
    meta.update(graph_sha256=sha(DEST/'graph.json'),reversed_sql_equal=True,plan_sha256=sha(HERE/'flow_plan.md'))
    save(DEST/'input_check.json',meta)
    print(meta)
