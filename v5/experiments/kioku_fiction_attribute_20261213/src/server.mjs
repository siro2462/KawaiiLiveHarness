import { createServer } from 'node:http';
import { createHash } from 'node:crypto';
import { execFile } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { openRepository } from './repository.mjs';
import { readMemoryGraph } from './memory-graph.mjs';
import { renderTranscript } from './transcript.mjs';
import { renderRestoration, restorationStylePolicy } from './restoration.mjs';

const runFile = promisify(execFile);
const retrievalScript = fileURLToPath(new URL('./retrieve-memory.py', import.meta.url));
const flowScript = fileURLToPath(new URL('./retrieve-flow.py', import.meta.url));
const retrievalPython = fileURLToPath(new URL(process.platform === 'win32'
  ? '../../Harness/.venv/Scripts/python.exe'
  : '../../Harness/.venv/bin/python', import.meta.url));

const assets = new Map([
  ['/topics', ['index.html', 'text/html']],
  ['/memory', ['memory.html', 'text/html']],
  ['/memory.mjs', ['memory.mjs', 'text/javascript']],
  ['/memory-elements.css', ['memory-elements.css', 'text/css']],
  ['/app.mjs', ['app.mjs', 'text/javascript']],
  ['/styles.css', ['styles.css', 'text/css']]
].map(([path, [file, type]]) => [
  path, { type, body: readFileSync(new URL('../public/' + file, import.meta.url)) }
]));

function readTranscriptMarker(file){
  try {
    const config=JSON.parse(readFileSync(join(dirname(file),'fiction.json'),'utf8'));
    return config.fiction === true;
  } catch(error) {
    if(error.code==='ENOENT') return false;
    throw error;
  }
}
export function createKiokuServer(primary, graph, backup = fileURLToPath(new URL('../backups/vtuber-20261213/data/', import.meta.url))) {
  const active = { dbPath:primary, graphDbPath:graph, repository:openRepository(primary) };
  const fiction = readTranscriptMarker(primary);
  const archive = { dbPath:join(backup, 'kioku.sqlite'), graphDbPath:join(backup, 'reference_graph.sqlite') };
  let archivedRepo;
  let retrievalInProgress = false;
  function readTranscriptReview(dbPath) {
    let review;
    try {
      review = JSON.parse(readFileSync(join(dirname(dbPath), 'transcript-review.json'), 'utf8'));
    } catch (error) {
      if (error.code === 'ENOENT') return null;
      throw error;
    }
    const current = createHash('sha256').update(readFileSync(dbPath)).digest('hex');
    return current === review.databaseSha256 ? review : null;
  }
  const server = createServer(async (req, res) => {
    function reply(status, type, body, cssPolicy = '') {
      res.writeHead(status, {
        'Content-Type': type + '; charset=utf-8',
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'self'; object-src 'none'; frame-ancestors 'none'" + cssPolicy
      });
      res.end(req.method === 'HEAD' ? undefined : body);
    }

    if (!/^(?:127\.0\.0\.1|localhost)(?::\d+)?$/i.test(req.headers.host ?? '')) {
      return reply(403, 'text/plain', 'Local access only');
    }
    if (!['GET', 'HEAD'].includes(req.method)) {
      res.setHeader('Allow', 'GET, HEAD');
      return reply(405, 'text/plain', 'Method not allowed');
    }
    const path = req.url.split('?')[0];
    const params = new URLSearchParams(req.url.split('?')[1]);
    const archived = params.get('dataset') === 'vtuber';
    const datasetSuffix = archived ? '?dataset=vtuber' : '';
    if (path === '/') {
      res.writeHead(302, { Location: '/memory'+datasetSuffix, 'Cache-Control': 'no-store' });
      return res.end();
    }
    const asset = assets.get(path);
    if (asset) {
      const cssPolicy = path === '/memory' ? "; style-src 'self' 'sha256-GoIQ0c6QpC1V79DyAdKh71Uogy2WFUkGK+lEf3b7eu8='" : '';
      return reply(200, asset.type, asset.body, cssPolicy);
    }

    try {
      if(archived) archive.repository = archivedRepo ??= openRepository(archive.dbPath);
      const { dbPath, graphDbPath, repository } = archived ? archive : active;
      if (path === '/fiction' || path === '/fiction/speech.txt') {
        const file = path === '/fiction' ? 'comparison.html' : 'speech.txt';
        const body = readFileSync(new URL('../reports/fiction/' + file, import.meta.url), 'utf8');
        if(file==='speech.txt') return reply(200,'text/plain',body);
        const style = body.split('<style>')[1].split('</style>')[0].replaceAll('\r\n','\n');
        const hash = createHash('sha256').update(style).digest('base64');
        return reply(200,'text/html',body, "; style-src 'sha256-" + hash + "'; script-src 'none'");
      }
      if (['/timeline', '/flow/comparison.html', '/flow/structure.html'].includes(path)) {
        const file = path === '/timeline' ? '/timeline.html' : path;
        const html = readFileSync(new URL('../reports' + file, import.meta.url), 'utf8');
        const digest = tag => {
          const body = html.split('<' + tag + '>')[1].split('</' + tag + '>')[0].replaceAll('\r\n', '\n');
          return "'sha256-" + createHash('sha256').update(body).digest('base64') + "'";
        };
        const script = path === '/timeline' ? digest('script') : "'none'";
        return reply(200, 'text/html', html, "; style-src " + digest('style') + "; script-src " + script);
      }
      if (path === '/api/memory-retrieval/topics') {
        return reply(200, 'application/json', JSON.stringify(repository.listRetrievalTopics()));
      }
      if (path === '/api/memory-retrieval') {
        const start = new URLSearchParams(req.url.split('?')[1]).get('start') ?? 'auto';
        if (start !== 'auto' && !repository.listRetrievalTopics().some(topic => topic.id === start)) {
          return reply(400, 'application/json', JSON.stringify({ error: '取り出せる要素がある話題を選んでください。' }));
        }
        if (retrievalInProgress) {
          return reply(429, 'application/json', JSON.stringify({ error: '別の記憶取り出しを実行中です。' }));
        }
        retrievalInProgress = true;
        try {
          const params = start === 'auto' ? [flowScript, dbPath] : [retrievalScript, dbPath, start];
          const { stdout } = await runFile(retrievalPython, ['-X', 'utf8', '-B', ...params], {
            windowsHide: true, timeout: 60000, maxBuffer: 2 * 1024 * 1024
          });
          const result = JSON.parse(stdout);
          return reply(result.error ? 400 : 200, 'application/json', JSON.stringify(result));
        } catch (error) {
          console.error('Memory retrieval failed:', error.message);
          return reply(503, 'application/json', JSON.stringify({ error: '記憶を取り出せませんでした。Kiokuの起動ログを確認してください。' }));
        } finally {
          retrievalInProgress = false;
        }
      }
      if (path === '/restoration' && graphDbPath) {
        return reply(200, 'text/html', renderRestoration(dbPath, graphDbPath, { inApp:true, datasetSuffix }), restorationStylePolicy);
      }
      if (path === '/exports/restoration.html' && graphDbPath) {
        const html = renderRestoration(dbPath, graphDbPath);
        res.setHeader('Content-Disposition', 'attachment; filename="kioku-restoration.html"');
        return reply(200, 'text/html', html);
      }
      if (path === '/transcript') {
        return reply(200, 'text/html', renderTranscript(repository.getTranscript(), readTranscriptReview(dbPath)).replace('href="/"','href="/memory'+datasetSuffix+'"'));
      }
      if (path === '/api/memory-graph' && graphDbPath) {
        return reply(200, 'application/json', JSON.stringify({...readMemoryGraph(dbPath, graphDbPath), fiction:!archived && fiction}));
      }
      if (path === '/api/topics') return reply(200, 'application/json', JSON.stringify(repository.listTopics()));
      const match = /^\/api\/topics\/([A-Za-z0-9_-]+)$/.exec(path);
      if (match) {
        const data = repository.getTopic(match[1]);
        if (data) return reply(200, 'application/json', JSON.stringify(data));
      }
      return reply(404, 'application/json', '{"error":"Not found"}');
    } catch (error) {
      console.error(error);
      return reply(500, 'application/json', '{"error":"Could not read Kioku"}');
    }
  });
  server.on('close', () => { active.repository.close(); archivedRepo?.close(); });
  return server;
}

if (process.argv[1] && fileURLToPath(import.meta.url).toLowerCase() === process.argv[1].toLowerCase()) {
  const port = Number(process.env.PORT ?? 4319);
  const dbPath = fileURLToPath(new URL('../data/kioku.sqlite', import.meta.url));
  const graphDbPath = fileURLToPath(new URL('../data/reference_graph.sqlite', import.meta.url));
  const server = createKiokuServer(dbPath, graphDbPath);
  server.listen(port, '127.0.0.1', () => {
    console.log('Kioku: http://127.0.0.1:' + server.address().port);
  });
}
