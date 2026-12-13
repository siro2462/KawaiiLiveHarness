"""Conditioned speech with a fixed selector, no original text or generated history in prompts."""
import json, sys, hashlib, os, time, traceback
from pathlib import Path
from collections import defaultdict
from contextlib import closing
R=Path(__file__).resolve().parent
ROOT=R.parents[1]
H=ROOT/'Harness'
OLD=ROOT/'Kioku/backups/vtuber-20261213'
OUT=R/'result'
MODEL=H/'support/kioku_attribute_lora_20261210_v1/adapter'
BASE=H/'base_model'
sys.path[:0]=[str(R/'app/analysis'),str(H)]
from build import ro, sha, read, check
from flow_input import export
from flow_select import Graph
from chain import pack_row

def save(f,data):
    tmp=f.with_suffix('.pending')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    os.replace(tmp,f)

def plan(arm):
    from tokenizers import Tokenizer
    db=(OLD if arm=='A' else R/'app')/'data/kioku.sqlite'
    if arm=='A':check(sha(db)==read(OLD/'verified.json')['data/kioku.sqlite'],'old DB')
    check(sha(OLD/'analysis/flow_select.py')==sha(R/'app/analysis/flow_select.py'),'selector changed')
    graph,lookup,meta=export(path=db)
    rev,keys,_=export(True,db)
    check(graph==rev and lookup==keys,'order leak')
    episodes=set(read(R/'protocol.json')['control']) if arm=='A' else None
    with closing(ro(db)) as c:
        if episodes:
            selected={eid for eid,ep in c.execute('select element_id,episode_id from element_context') if ep in episodes}
            keep={k for k,v in lookup.items() if v in selected}
            graph=dict(nodes=[n for n in graph['nodes'] if n['id'] in keep],edges=[(x,y,t) for x,y,t in graph['edges'] if x in keep and y in keep])
        route=Graph(graph).walk('graph',20261213)
        ids=[lookup[key] for key,_,reuse in route if not reuse]
        check(len(ids)==len(set(ids))==len(graph['nodes']),'coverage')
        pos={k:i for i,k in enumerate(ids)}
        check(all(pos[a]<pos[b] for a,b in c.execute('select src,dst from event_before') if a in pos and b in pos),'time')
        info={q['element_id']:dict(q) for q in c.execute("""SELECT m.element_id, m.kind,m.label,t.label AS core,a.attribute_id,a.label AS attribute,c.episode_id,e.title,c.stage FROM memory_elements m JOIN attributes a USING(attribute_id) JOIN topics t USING(topic_id) JOIN element_context c USING(element_id) JOIN episodes e USING(episode_id)""")}
        evidence=defaultdict(list)
        for item in c.execute("select element_id, line_no, start_char, end_char,quote,text from element_evidence join source_lines using(line_no) order by line_no,start_char"):
            eid,line,a,b,quote,text=item
            check(text.encode('utf-16-le')[2*a:2*b].decode('utf-16-le')==quote,'offset')
            evidence[eid].append(dict(line=line,start=a,end=b,quote=quote,text=text))
    train=read(MODEL.parent/'dataset.json')['train']
    seen={e for x in train for e in x['element_ids']}
    labels={k for x in train for k in x['elements']}
    prev=read(H/'support/kioku_e5_all_attribute_elements_20261210_v1/experiment.json')
    for q in prev['plan']:check(pack_row(q)==q['prompt'],'prompt drift')
    for q in train:check(pack_row(dict(core=q['core'][0],attribute=q['attributes'][0],elements=q['elements']))==q['prompt'],'training prompt drift')
    tok=Tokenizer.from_file(str(BASE/'tokenizer.json'))
    rows=[]
    for i,(k,why,reuse) in enumerate(route,1):
        eid=lookup[k]; rec=info[eid]
        check(evidence[eid],'source')
        if not rows or rows[-1]['attribute_id']!=rec['attribute_id']:
            rows.append(dict(id=arm+str(len(rows)+1).zfill(2),core=rec['core'],attribute=rec['attribute'],attribute_id=rec['attribute_id'],elements=[],records=[]))
        row=rows[-1]
        row['elements'].append(rec['label'])
        row['records'].append(dict(**rec,step=i,reason=why,repeat=reuse,train=eid in seen or rec['label'] in labels,evidence=evidence[eid]))
    for q in rows:
        q['prompt']=pack_row(q)
        q['tokens']=len(tok.encode(q['prompt'],add_special_tokens=False).ids)+1
        check(q['tokens']+prev['settings']['max_new_tokens']<=2048,'context')
    size=dict(calls=len(rows),elements=len(ids),steps=len(route),overlap=sum(info[e]['label'] in labels or e in seen for e in ids),episodes=len({info[e]['episode_id'] for e in ids}),topics=len({info[e]['core'] for e in ids}),attributes=len({info[e]['attribute_id'] for e in ids}))
    check(size['episodes']==14 and size['elements']==79,'cohort size '+str(size))
    if arm=='B':check(size['overlap']==0,'training label overlap')
    out=OUT/(arm+'-plan.json')
    check(not out.exists(),'frozen')
    check(sha(MODEL/'adapter_model.safetensors')==prev['adapter_sha256'],'adapter')
    save(out,dict(summary=size,settings=prev['settings'],seed=prev['seed'],adapter=prev['adapter_sha256'],selector=sha(R/'app/analysis/flow_select.py'),db=sha(db),plan=rows))
    print(arm,size,sha(out))
    print('sizes',[len(q['elements']) for q in rows])

def generate(arm):
    planfile=OUT/(arm+'-plan.json')
    exp=read(planfile)
    file=OUT/(arm+'-generation.json')
    if file.exists():raise RuntimeError('No second sampling')
    state=dict(status='starting',plan_sha=sha(planfile),outputs={})
    (OUT/(arm+'-launch.json')).open('x').write(json.dumps(dict(pid=os.getpid(),plan=sha(planfile))))
    save(file,state)
    try:
        import torch
        from peft import PeftModel
        from tokenizers import Tokenizer
        from transformers import AutoModelForMultimodalLM, BitsAndBytesConfig
        check(torch.cuda.is_available() and torch.cuda.mem_get_info()[0]>=14*1024**3,'GPU busy')
        pre=read(MODEL.parent/'preflight.json')
        check(sha(BASE/'config.json')==pre['base_config_sha256'] and sha(BASE/'tokenizer.json')==pre['tokenizer_sha256'],'base')
        check(sha(MODEL/'adapter_model.safetensors')==exp['adapter'],'adapter')
        tok=Tokenizer.from_file(str(BASE/'tokenizer.json'))
        bos,eos=(tok.token_to_id(t) for t in ('<bos>','<eos>'))
        quant=BitsAndBytesConfig(load_in_4bit=True,bnb_4bit_quant_type='nf4',bnb_4bit_use_double_quant=True,bnb_4bit_compute_dtype=torch.bfloat16)
        base=AutoModelForMultimodalLM.from_pretrained(str(BASE),local_files_only=True,quantization_config=quant,dtype=torch.bfloat16,device_map={'':'cuda:0'},low_cpu_mem_usage=True,attn_implementation='sdpa')
        model=PeftModel.from_pretrained(base,str(MODEL),is_trainable=False,local_files_only=True).eval()
        state.update(status='running',gpu=torch.cuda.get_device_name(),torch=str(torch.__version__))
        save(file,state)
        for row in exp['plan']:
            prompt=pack_row(row)
            seq=[bos]+tok.encode(prompt,add_special_tokens=False).ids
            check(prompt==row['prompt'] and len(seq)==row['tokens'],'input')
            x=torch.tensor([seq],device='cuda:0')
            torch.manual_seed(exp['seed'])
            t=time.monotonic()
            with torch.inference_mode():
                out=model.generate(input_ids=x,attention_mask=torch.ones_like(x),eos_token_id=eos,pad_token_id=eos,**exp['settings'])
            new=out[0,len(seq):].tolist()
            seconds=time.monotonic()-t
            ended=bool(new and new[-1]==eos)
            text=tok.decode(new[:-1] if ended else new,skip_special_tokens=False)
            state['outputs'][row['id']]=dict(text=text,token_ids=new,eos=ended,seconds=round(seconds,3),prompt=prompt,prior=None)
            save(file,state)
            print(row['id'],len(new),ended,round(seconds,2),flush=True)
        check(sha(planfile)==state['plan_sha'] and sha(MODEL/'adapter_model.safetensors')==exp['adapter'],'changed')
        state['status']='complete'
        save(file,state)
    except BaseException:
        state.update(status='failed',error=traceback.format_exc())
        save(file,state)
        raise
if __name__=='__main__':
    assert sys.argv[2] in ('A','B')
    {'plan':plan,'generate':generate}[sys.argv[1]](sys.argv[2])
