// PURPOSE: Test file that checks system map.test for honeycomb.
// Two tests for the system map, from the system-map-drift skill:
// 1. the LIVE routes exist and the page is served (with the stated refusals);
// 2. the typed gate rows match scripts/gate_sheet.py.
const test = require('node:test');
const assert = require('node:assert/strict');
const { spawn, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');
const PYTHON = process.env.PYTHON || 'python3';

function sheet() {
  const code = "import json, sys; sys.path.insert(0, 'scripts'); import gate_sheet; print(json.dumps({'gates': [list(g) for g in gate_sheet.GATES], 'files': [list(f) for f in gate_sheet.FILES], 'refusals': gate_sheet.refusals()}))";
  const out = spawnSync(PYTHON, ['-c', code], { cwd: ROOT, encoding: 'utf8' });
  assert.equal(out.status, 0, out.stderr);
  return JSON.parse(out.stdout);
}

function startServer() {
  const child = spawn(PYTHON, ['scripts/system_map.py', '--port', '0'], { cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe'] });
  let buffer = '';
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { child.kill('SIGKILL'); reject(new Error(`server did not print its start line: ${buffer}`)); }, 8000);
    child.stdout.setEncoding('utf8');
    child.stdout.on('data', (chunk) => {
      buffer += chunk;
      const m = buffer.match(/^listening on http:\/\/([^:\s]+):(\d+)\s*$/m);
      if (m) {
        clearTimeout(timer);
        resolve({ child, host: m[1], port: Number(m[2]) });
      }
    });
    child.on('exit', (code) => { clearTimeout(timer); reject(new Error(`server exited ${code}: ${buffer}`)); });
  });
}

function stop(child) {
  if (!child || child.killed) return Promise.resolve();
  return new Promise((resolve) => {
    child.once('exit', resolve);
    child.kill('SIGTERM');
    const timer = setTimeout(() => { try { child.kill('SIGKILL'); } catch { /* strict: best-effort cleanup; failure is intentionally ignored (reviewed 2026-12-31) */  /* gone */ } resolve(); }, 1000);
    timer.unref();
  });
}

test('routes exist and the page is served', async () => {
  const source = fs.readFileSync(path.join(ROOT, 'scripts', 'system_map.py'), 'utf8');
  const found = new Set([...source.matchAll(/["'](\/live\/[a-z0-9_-]+)["']\s*:/g)].map((m) => m[1]));
  assert.ok(found.size >= 10, `expected the LIVE routes in scripts/system_map.py, found ${found.size}`);
  const live = spawnSync(PYTHON, ['-c', "import json, sys; sys.path.insert(0, 'scripts'); import system_map; print(json.dumps(sorted(system_map.LIVE)))"], { cwd: ROOT, encoding: 'utf8' });
  assert.equal(live.status, 0, live.stderr);
  assert.deepEqual([...found].sort(), JSON.parse(live.stdout));
  assert.ok(found.has('/live/gates'));

  const { child, port } = await startServer();
  try {
    const base = `http://127.0.0.1:${port}`;
    const page = await fetch(`${base}/`);
    assert.equal(page.status, 200);
    const html = await page.text();
    assert.match(html, /id="gate-DSP-001"/);
    assert.match(html, /\/live\/gates/);
    const gates = await (await fetch(`${base}/live/gates`)).json();
    assert.equal(gates.ok, true);
    const expected = sheet();
    assert.equal(gates.data.gates.length, expected.gates.length);
    assert.deepEqual(gates.data.gates.map((g) => [g.code, g.name, g.rule]), expected.gates);
    const unknown = await fetch(`${base}/live/not_a_real_route`);
    assert.equal(unknown.status, 404);
    const miss = await unknown.json();
    assert.equal(miss.ok, false);
    assert.match(miss.error, /no_such_live_route/);
    const posted = await fetch(`${base}/live/queue`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: '{}' });
    assert.equal(posted.status, 405);
    const refusal = await posted.json();
    assert.equal(refusal.ok, false);
    assert.match(refusal.error, /read_only/);
  } finally {
    await stop(child);
  }

  const missingCode = "import sys, tempfile; sys.path.insert(0, 'scripts'); import system_map; system_map.ROOT = tempfile.mkdtemp(); from http.server import ThreadingHTTPServer; s = ThreadingHTTPServer(('127.0.0.1', 0), system_map.Handler); print(s.server_address[1], flush=True); s.serve_forever()";
  const missing = spawn(PYTHON, ['-c', missingCode], { cwd: ROOT, stdio: ['ignore', 'pipe', 'pipe'] });
  try {
    const port2 = await new Promise((resolve, reject) => {
      let buf = '';
      const timer = setTimeout(() => reject(new Error('missing-page server did not print a port')), 5000);
      missing.stdout.setEncoding('utf8');
      missing.stdout.on('data', (chunk) => {
        buf += chunk;
        const m = buf.match(/^(\d+)\s*$/m);
        if (m) { clearTimeout(timer); resolve(Number(m[1])); }
      });
    });
    const answer = await fetch(`http://127.0.0.1:${port2}/`);
    assert.equal(answer.status, 500);
    const body = await answer.json();
    assert.equal(body.ok, false);
    assert.match(body.error, /map_missing/);
    assert.match(body.error, /docs\/system-map\.html/);
  } finally {
    await stop(missing);
  }
});

function typedRows() {
  const html = fs.readFileSync(path.join(ROOT, 'docs', 'system-map.html'), 'utf8');
  const re = /<tr id="gate-([A-Z0-9-]+)">\s*<td><code>([^<]+)<\/code><\/td>\s*<td><code>([^<]+)<\/code><\/td>\s*<td class="rule">([^<]*)<\/td>\s*<\/tr>/g;
  const rows = [];
  let m;
  while ((m = re.exec(html))) rows.push({ code: m[1], codeCell: m[2].trim(), name: m[3].trim(), rule: m[4].trim() });
  return rows;
}

test('typed rows match the sheet', () => {
  const expected = sheet();
  assert.ok(expected.gates.length > 0, 'gate_sheet.py has no gates');
  assert.ok(expected.refusals.length > 0, 'gate_sheet.py has no refusals');
  for (const [file] of expected.files) {
    assert.ok(fs.existsSync(path.join(ROOT, file)), `gate_sheet.py FILES names a missing path: ${file}`);
  }
  const typed = typedRows();
  const typedByCode = new Map(typed.map((row) => [row.code, row]));
  const sheetCodes = new Set(expected.gates.map(([code]) => code));
  for (const row of typed) {
    if (!sheetCodes.has(row.code)) assert.fail(`${row.code} is typed into the page and not in gate_sheet.py`);
  }
  for (const [code, name, rule] of expected.gates) {
    const row = typedByCode.get(code);
    if (!row) assert.fail(`${code} is in gate_sheet.py and not typed into the page`);
    assert.equal(row.codeCell, code, `${code} id differs from its first code cell on the page`);
    assert.equal(row.name, name, `${code} name differs between the page and gate_sheet.py`);
    assert.equal(row.rule, rule, `${code} rule differs between the page and gate_sheet.py`);
  }
  assert.deepEqual(typed.map((r) => [r.code, r.name, r.rule]), expected.gates);
});
