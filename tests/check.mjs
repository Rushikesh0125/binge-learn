// Checks every show/viewer/level combination. Run: node tests/check.mjs
import { readFileSync, existsSync } from 'node:fs';
import { plan, heard, TAIL, LEAD, MIN_QUIET } from '../web/timeline.js';
const read = (f) => JSON.parse(readFileSync(new URL(f, import.meta.url), 'utf8'));
const content = read('../web/content.json');
const manifest = existsSync(new URL('../web/manifest.json', import.meta.url)) ? read('../web/manifest.json') : { clips: {} };
const codes = Object.keys(content.langs);
const fail = [], dropped = {};
const ok = (c, m) => { if (!c) fail.push(m); };

const rids = Object.keys(content.langs.en.r).sort().join();
for (const [k, L] of Object.entries(content.langs)) {
  ok(L.lines.length === content.scene.length, `${k}: ${L.lines.length} lines`);
  ok(Object.keys(L.r).sort().join() === rids, `${k}: remark ids differ`);
}
let pairs = 0;
for (const s of codes) for (const v of codes) {
  if (s === v) { ok(plan(content, manifest, s, v, 3).cues.length === 0, `${s}: remarks in own language`); continue; }
  pairs++;
  let last = 0;
  for (const level of [1, 2, 3]) {
    const p = plan(content, manifest, s, v, level), tag = `${s}>${v} L${level}`;
    for (const c of p.cues) {
      for (const l of p.lines) ok(c.end + TAIL <= l.start + 1e-6 || c.start >= l.end + LEAD - 1e-6, `${tag}: ${c.id} overlaps line ${l.i}`);
    }
    for (let i = 1; i < p.cues.length; i++) ok(p.cues[i].start - p.cues[i - 1].end >= MIN_QUIET - 1e-6, `${tag}: remarks too close`);
    ok(p.cues.filter((c) => c.kind === 'teach').length === 3, `${tag}: teaches ${JSON.stringify(p.dropped)}`);
    ok(p.cues.length >= last, `${tag}: fewer remarks than the quieter level`); last = p.cues.length;
    if (level >= 2) for (const w of Object.keys(content.langs[s].words)) {
      const shared = content.langs[s].words[w][2] === content.langs[v].words[w][2];
      if (content.langs[s].facts?.[w]?.[v] && !shared) ok(p.cues.some((c) => c.kind === 'fact' && c.word === w), `${tag}: fact for ${w} missing ${JSON.stringify(p.dropped)}`);
    }
    if (level === 2) for (const [w, n] of Object.entries(heard(content, p, s))) ok(n >= 3, `${tag}: "${w}" heard ${n}x`);
    if (level === 3) for (const d of p.dropped) dropped[`${d.id}: ${d.why.replace(/ by.*/, '')}`] = (dropped[`${d.id}: ${d.why.replace(/ by.*/, '')}`] ?? 0) + 1;
  }
}
for (const id of read('../web/plans/index.json')) {
  const L = read(`../web/plans/${id}.json`);
  const kinds = L.moves.map((m) => m.move);
  ok(new Set(kinds).size >= 4, `${id}: fewer than 4 kinds of remark`);
  kinds.forEach((k, i) => ok(!i || k !== kinds[i - 1], `${id}: ${k} twice in a row`));
  for (const level of [1, 2, 3]) {
    const p = plan(content, manifest, L.show, L.viewer, level, L);
    ok(!p.dropped.length, `${id} L${level}: ${JSON.stringify(p.dropped)}`);
    for (const c of p.cues) for (const l of p.lines) ok(c.end + TAIL <= l.start + 1e-6 || c.start >= l.end + LEAD - 1e-6, `${id} L${level}: ${c.id} overlaps line ${l.i}`);
    console.log(`curriculum ${id} level ${level}: ${p.cues.map((c) => c.id).join(', ')}`);
  }
}
const voiced = Object.keys(manifest.clips).length;
console.log(`${pairs} pairs x 3 levels, ${voiced ? voiced + ' voiced clips' : 'ESTIMATED durations (no voices yet)'}`);
console.log('dropped at talkative:', dropped);
if (fail.length) { console.error(`${fail.length} FAILED\n` + fail.slice(0, 20).join('\n')); process.exit(1); }
console.log('all checks passed');
