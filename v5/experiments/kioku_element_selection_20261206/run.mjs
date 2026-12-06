import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { selectElements } from './select-elements.mjs';

const [kiokuDir, output, coreId, attributeId, checkCoreId, checkAttributeId, sourceComparison] = process.argv.slice(2);
if (!kiokuDir || !output || !coreId || !attributeId || !checkCoreId || !checkAttributeId) {
  throw new Error('Usage: node run.mjs KIOKU_DIRECTORY OUTPUT_HTML CORE ATTRIBUTE CHECK_CORE CHECK_ATTRIBUTE [BASELINE_HTML]');
}
const { readMemoryGraph } = await import(pathToFileURL(resolve(kiokuDir, 'src/memory-graph.mjs')));
const memoryPath = resolve(kiokuDir, 'data/kioku.sqlite');
const graphPath = resolve(kiokuDir, 'data/reference_graph.sqlite');
const hashes = () => [memoryPath, graphPath].map(path => createHash('sha256').update(readFileSync(path)).digest('hex'));
const initialHashes = hashes();
const graph = readMemoryGraph(memoryPath, graphPath);
const seeds = Array.from({ length: 10 }, (_, index) => index + 1);

function firstPosition(element) {
  return element.evidence[0];
}

function sourceOrder(a, b) {
  const x = firstPosition(a);
  const y = firstPosition(b);
  return x.line - y.line || x.start - y.start || x.end - y.end || a.id.localeCompare(b.id);
}

function evaluateAttribute(coreId, nodeId, seeds) {
  const core = graph.cores[coreId];
  const attribute = graph.attrs[nodeId];
  assert.ok(core && attribute?.bridge.includes(coreId), 'Attribute must connect to the specified core.');
  const elements = graph.elements.filter(element => element.nodeId === nodeId);
  assert.ok(elements.length >= 2, 'Attribute requires at least two elements.');
  assert.equal(new Set(elements.map(element => element.attributeId)).size, 1, 'Expected one database attribute.');
  const byId = new Map(elements.map(element => [element.id, element]));
  const input = elements.map(({ id, relations }) => ({ id, relations }));
  const edges = input.flatMap(({ id, relations = [] }) =>
    relations.filter(({ toId }) => byId.has(toId)).map(({ toId }) => [id, toId]));
  const baseline = [...elements].sort(sourceOrder);
  const runs = seeds.map(seed => {
    const steps = selectElements(input, seed);
    assert.deepEqual(steps, selectElements([...input].reverse(), seed));
    assert.deepEqual(steps.map(step => step.id).sort(), [...byId.keys()].sort());
    const position = new Map(steps.map((step, index) => [step.id, index]));
    assert.ok(edges.every(([from, to]) => position.get(from) < position.get(to)));
    return { seed, steps: steps.map(({ id, reason }) => ({ element:byId.get(id), reason })) };
  });
  return {
    core:core.label, attribute:attribute.label, baseline, runs, edgeCount:edges.length,
    distinct:new Set(runs.map(run => run.steps.map(({ element }) => element.id).join(','))).size
  };
}

const main = evaluateAttribute(coreId, attributeId, seeds);
const check = evaluateAttribute(checkCoreId, checkAttributeId, [1]);
assert.ok(check.edgeCount > 0, 'The verification attribute needs at least one stored relation.');
assert.ok(check.runs[0].steps.some(({ reason }) => ['causes','motivates','precedes'].includes(reason)));

const populated = new Set(graph.elements.map(({ nodeId }) => nodeId));
const alternatives = Object.entries(graph.attrs).flatMap(([id, a]) => {
  if (!populated.has(id) || !a.bridge.includes(coreId)) return [];
  return a.bridge.filter(destination => destination !== coreId &&
    Object.entries(graph.attrs).some(([nextId, next]) =>
      nextId !== id && populated.has(nextId) && next.bridge.includes(destination)))
    .map(destination => ({ attribute:a.label, core:graph.cores[destination].label }));
});

const escape = text => String(text).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const kinds = {fact:'事実',experience:'体験',state:'状態',emotion:'感情',reason:'理由',example:'具体例',speech_act:'発話操作'};
const reasons = {start:'開始時の抽選',draw:'未使用の候補から抽選',causes:'因果',motivates:'動機',precedes:'前後関係'};
const criteria = ['話題の一貫性','展開の自然さ','話題遷移','情報量','重複の少なさ','多様性'];

function elementCell(element) {
  const mark = '<span class="pill pill-'+escape(element.kind)+'">'+escape(kinds[element.kind])+'</span> ';
  const line = firstPosition(element).line;
  const link = sourceComparison
    ? '<a class="source" href="'+escape(sourceComparison)+'#L'+line+'">L'+line+'</a>'
    : '<small class="source">L'+line+'</small>';
  return mark + escape(element.label) + ' ' + link;
}

function renderRun({ baseline }, run, first) {
  const rows = run.steps.map(({ element, reason }, index) =>
    '<tr><th scope="row">'+(index+1)+'</th><td>'+elementCell(baseline[index])+'</td><td>'+elementCell(element)+
    '<small class="reason">'+escape(reasons[reason])+'</small></td></tr>').join('\n');
  return '<details'+(first?' open':'')+'><summary>シード '+run.seed+'</summary>'+
    '<table><colgroup><col class="number"><col><col></colgroup><thead><tr><th scope="col">順</th>'+
    '<th scope="col">A 原文の順</th><th scope="col">B アルゴリズムの順</th></tr></thead><tbody>'+
    rows+'</tbody></table></details>';
}

const options = '<option value="">未評価</option>' +
  Array.from({length:5},(_,i)=>'<option>'+(i+1)+'</option>').join('');
const ratings = criteria.map(item=>'<label>'+escape(item)+' <select name="'+escape(item)+'">'+options+'</select></label>').join('');
const html = '<!doctype html>\n<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+
  '<title>Kioku 記憶選択の比較</title><style>'+
  'body{margin:24px;font:15px/1.65 system-ui,sans-serif;color:#202327}main{max-width:1100px;margin:auto}h1{font-size:1.45rem}h2{font-size:1.1rem;margin-top:28px}p{margin:0 0 12px}details{margin:8px 0}summary{cursor:pointer;padding:6px 9px;background:#f1f3f5}table{border-collapse:collapse;table-layout:fixed;width:100%;margin-bottom:12px}th,td{border:1px solid #d7dade;padding:7px 9px;vertical-align:top;text-align:left;overflow-wrap:anywhere}thead th{background:#f8f9fa}.number{width:3.2em}.source,.reason{font-size:.83em;color:#545b63}.reason{display:block;margin-top:4px}.pill{display:inline-block;border-radius:999px;padding:0 .5em;font-size:.78em;font-weight:600;white-space:nowrap}.pill-fact{color:#174878;background:#e4f0ff}.pill-experience{color:#165744;background:#e3f4eb}.pill-state{color:#374151;background:#edf0f4}.pill-emotion{color:#8c2451;background:#fce6ef}.pill-reason{color:#704421;background:#faedda}.pill-example{color:#50408d;background:#efebfe}.pill-speech_act{color:#125660;background:#e0f3f5}.fields{display:flex;flex-wrap:wrap;gap:8px 16px;margin:8px 0}textarea{display:block;width:100%;max-width:60ch;box-sizing:border-box;font:inherit}button{margin-top:8px;padding:3px 10px}#copied{margin-left:8px}@media(max-width:620px){body{margin:10px}th,td{padding:5px}.number{width:2em}}'+
  '</style></head><body><main><h1>Kioku 記憶選択の比較</h1>'+
  '<p>'+escape(main.core)+' → '+escape(main.attribute)+'。各方式で'+main.baseline.length+'要素。'+
  main.runs.length+'シードで'+main.distinct+'通りの順番。</p>'+
  '<p>同じ属性の未使用要素をシード付きで選びます。登録された関係で次に進める場合はその要素を優先します。</p>'+
  main.runs.map((run,i)=>renderRun(main,run,i===0)).join('\n')+
  '<h2>登録済みの関係の確認</h2><p>'+escape(check.core)+' → '+escape(check.attribute)+'。'+check.edgeCount+
  '件の関係が指定する順番を確認しました。</p>'+renderRun(check,check.runs[0],false)+
  '<h2>人間による評価</h2><form id="ratings"><label>シード <select name="シード">'+
  seeds.map(seed=>'<option>'+seed+'</option>').join('')+'</select></label><div class="fields">'+ratings+
  '</div><label>問題点・改善点<textarea name="問題点・改善点" rows="3"></textarea></label>'+
  '<button type="button" id="copy">評価結果をコピー</button><span id="copied" role="status"></span>'+
  '<textarea id="export" rows="5" aria-label="コピー用の評価結果" hidden readonly></textarea></form>'+
  '<h2>グラフ上の話題遷移候補</h2><p>共有属性と移動先のコア。要素間の人間評価後に遷移を検証します。</p><ul>'+
  alternatives.map(({attribute,core})=>'<li>'+escape(attribute)+' → '+escape(core)+'</li>').join('')+
  '</ul></main><script>'+
  'const form=document.getElementById("ratings");const status=document.getElementById("copied");const output=document.getElementById("export");'+
  'document.getElementById("copy").onclick=async()=>{const text=[...new FormData(form)].map(([key,value])=>key+" "+(value||"未評価")).join("\\n");'+
  'try{await navigator.clipboard.writeText(text);status.textContent="コピーしました";output.hidden=true;}catch{output.value=text;output.hidden=false;output.focus();output.select();status.textContent="表示された評価結果をコピーできます";}};'+
  '</script></body></html>';

assert.deepEqual(hashes(), initialHashes);
writeFileSync(output, html, { encoding:'utf8', flag:'wx' });
const summary = {
  collectionElements:graph.elements.length,
  elementsPerRun:main.baseline.length,
  seeds,
  distinctSequences:main.distinct,
  explicitRelationsInMainAttribute:main.edgeCount,
  verificationElements:check.baseline.length,
  verifiedRelations:check.edgeCount,
  adjacentRelationsFollowed:check.runs[0].steps.filter(({reason})=>['causes','motivates','precedes'].includes(reason)).length,
  availableBridges:alternatives.length,
  distinctReachableCores:new Set(alternatives.map(option=>option.core)).size,
  dbsUnchanged:true,
  humanEvaluation:'pending'
};
console.log(JSON.stringify(summary,null,2));
