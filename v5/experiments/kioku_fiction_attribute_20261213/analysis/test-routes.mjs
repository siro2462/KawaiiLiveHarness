import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { once } from 'node:events';
import { createKiokuServer } from '../src/server.mjs';
const path = s => fileURLToPath(new URL('../'+s,import.meta.url));
const expected = readFileSync(path('reports/timeline.html'),'utf8');
const app = createKiokuServer(path('data/kioku.sqlite'),path('data/reference_graph.sqlite'));
const fiction=existsSync(path('data/fiction.json'));
const http = process.argv.includes('--http');
async function request(route) {
  if (http) {
    const res=await fetch('http://127.0.0.1:'+app.address().port+route,{signal:AbortSignal.timeout(65000)});
    return [res.status, res.headers.get('content-security-policy'), await res.text()];
  }
  return new Promise((resolve,reject)=>{
    let status,policy;
    const res = {writeHead(code,headers){status=code;policy=headers['Content-Security-Policy']},
      end(s){resolve([status,policy,String(s)])},setHeader(){}};
    app.emit('request',{method:'GET',url:route,headers:{host:'localhost'}},res);
  });
}
try {
  if(http){app.listen(0,'127.0.0.1'); await once(app,'listening')}
  for (const route of ['/timeline','/memory','/api/memory-graph','/restoration','/transcript','/api/memory-retrieval/topics','/flow/comparison.html','/flow/structure.html']) {
    const [code,policy,body]=await request(route);
    assert.equal(code,200,route);
    if(route==='/timeline' || route.startsWith('/flow/')){
      assert(body===(route==='/timeline' ? expected : readFileSync(path('reports'+route),'utf8')),'export mismatch');
      for(const tag of (route==='/timeline' ? ['style','script'] : ['style'])){
        const s=body.split('<'+tag+'>')[1].split('</'+tag+'>')[0].replaceAll('\r\n','\n');
        assert(policy.includes(createHash('sha256').update(s).digest('base64')),'CSP '+tag);
      }
    }
    console.log(http?'HTTP':'handler',code,route,body.length);
  }
  const accepted = JSON.parse(readFileSync(path('reports/flow/selected.json'),'utf8')).steps;
  if (fiction) {
    const [ok,,current]=await request('/api/memory-retrieval?start=auto');
    assert.equal(ok,200);
    const records=JSON.parse(current).topics.flatMap(t=>t.attributes.flatMap(a=>a.elements));
    const info=JSON.parse(readFileSync(path('data/fiction.json'),'utf8'));
    assert.equal(records.length,info.elements);
    assert.equal(new Set(records.map(e=>e.id)).size,info.elements);
    assert(records.every((e,i)=>e.evidence.length && e.step===i+1 && !e.repeat));
    if (info.routeSha256) assert.equal(createHash('sha256').update(records.map(e=>e.id).join('\n')).digest('hex'),info.routeSha256);
    for(const suffix of ['','?dataset=vtuber']){
      for(const url of ['/restoration','/exports/restoration.html','/api/memory-graph','/api/topics','/transcript']){
        const [status,,txt]=await request(url+suffix);
        assert.equal(status,200);
        if(url==='/api/memory-graph'){
          const graph=JSON.parse(txt);
          assert.equal(graph.fiction,!suffix);
          assert.equal(graph.elements.length,suffix?599:info.elements);
        }
        if(url==='/restoration')assert(txt.includes('/memory'+suffix+'"'));
      }
    }
    const [status,policy,html]=await request('/fiction');
    assert.equal(status,200);
    assert(policy.includes(createHash('sha256').update(html.split('<style>')[1].split('</style>')[0].replaceAll('\r\n','\n')).digest('base64')));
    assert.equal((await request('/fiction/speech.txt'))[0],200);
    console.log('Fiction, archive, reports OK',records.length);
  }
  const [code,,body] = await request('/api/memory-retrieval?start=auto'+(fiction?'&dataset=vtuber':''));
  assert.equal(code,200,body.slice(0,100));
  const {mode, topics} = JSON.parse(body);
  assert.equal(mode,'graph');
  const steps = topics.flatMap(t=>t.attributes.flatMap(a=>a.elements));
  assert.equal(steps.length,599);
  for (const [i,s] of steps.entries()) {
    const {id,reason,step,repeat} = s;
    for(const [key,value] of Object.entries({id,reason,step,repeat})) assert.equal(value,accepted[i][key],key+' at '+i);
    assert(s.evidence.length && s.evidence.every(hit=>hit.line>0 && hit.quote));
  }
  assert.equal((await request('/api/memory-retrieval?start=invalid'))[0],400);
  assert.equal((await request('/flow/selected.json'))[0],404);
  console.log('Approved route OK',steps.length,'elements',topics.length,'segments');
  if(process.argv.includes('--legacy')) {
    const [status,,data] = await request('/api/memory-retrieval?start='+encodeURIComponent(topics[0].id)+(fiction?'&dataset=vtuber':''));
    assert.equal(status,200);
    const legacy = JSON.parse(data);
    assert.equal(legacy.topics[0].id,topics[0].id);
    assert.equal(legacy.topics.length,10);
    console.log('E5 OK');
  }
} finally {
  if(http)app.close();else app.emit('close');
}
