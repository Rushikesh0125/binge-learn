import { plan, heard, DUCK } from './timeline.js';
const $ = (id) => document.getElementById(id);
const content = await (await fetch('content.json')).json();
const res = await fetch('manifest.json').catch(() => null);
const manifest = res?.ok ? await res.json() : { clips: {} };

const lessons = {};
for (const id of await (await fetch('plans/index.json')).json()) lessons[id] = await (await fetch(`plans/${id}.json`)).json();
const lesson = () => lessons[`${show()}_${viewer()}`] ?? null;

let ctx, master, room, playing = false, ended = false, p, origin = 0, at = 0, live = [], token = 0;
const buffers = new Map();
const level = () => +document.querySelector('[name=level]:checked').value;
const show = () => $('show').value, viewer = () => $('viewer').value;

for (const [k, L] of Object.entries(content.langs))
  for (const id of ['show', 'viewer']) $(id).add(new Option(k === 'en' ? L.name : `${L.name} · ${L.native}`, k));
const q = new URLSearchParams(location.search);
$('show').value = content.langs[q.get('show')] ? q.get('show') : 'ta';
$('viewer').value = content.langs[q.get('friend')] ? q.get('friend') : 'hi';

function audio() {
  if (ctx) return;
  ctx = new AudioContext();
  master = ctx.createGain(); master.connect(ctx.destination);
  // Soft kitchen hiss, so the friend has a room to lower their voice in.
  room = ctx.createGain(); room.gain.value = 1; room.connect(master);
  const b = ctx.createBuffer(1, ctx.sampleRate * 3, ctx.sampleRate), d = b.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  const n = new AudioBufferSourceNode(ctx, { buffer: b, loop: true });
  n.connect(new BiquadFilterNode(ctx, { type: 'bandpass', frequency: 2400, Q: 0.5 })).connect(new GainNode(ctx, { gain: 0.012 })).connect(room);
  n.start();
}

async function load(clips) {
  await Promise.all(clips.filter((c) => c.src && !buffers.has(c.src)).map(async (c) => {
    const r = await fetch(c.src);
    if (!r.ok) throw new Error(`Missing audio file ${c.src}`);
    buffers.set(c.src, await ctx.decodeAudioData(await r.arrayBuffer()));
  }));
}

// Play one clip that belongs at scene time `when`; without a recording, murmur in its place.
function speak(c, when, role, from) {
  const t0 = origin + when, skip = Math.max(0, from - when);
  if (skip >= c.dur) return;
  const out = new StereoPannerNode(ctx, { pan: role === 'F' ? 0.35 : role === 'G' ? -0.15 : 0.1 });
  out.connect(master);
  if (c.src) {
    const s = new AudioBufferSourceNode(ctx, { buffer: buffers.get(c.src) });
    s.connect(out); s.start(Math.max(t0, ctx.currentTime), skip); live.push(s);
    return;
  }
  const base = { G: 250, B: 150, F: 330 }[role];
  for (let x = 0, i = 0; x < c.dur - 0.1; x += 0.13, i++) {
    if (x < skip) continue;
    const o = new OscillatorNode(ctx, { type: 'triangle', frequency: base * (1 + 0.16 * Math.sin(i * 2.3 + c.text.length)) });
    const g = new GainNode(ctx, { gain: 0 });
    g.gain.setTargetAtTime(0.1, t0 + x, 0.01); g.gain.setTargetAtTime(0, t0 + x + 0.07, 0.02);
    o.connect(g).connect(out); o.start(t0 + x); o.stop(t0 + x + 0.16); live.push(o);
  }
}

function silence() { for (const s of live) { try { s.stop(); } catch {} } live = []; }

async function start(from) {
  const mine = ++token;
  audio(); silence();
  const buttons = $('play'); buttons.disabled = true;
  try {
    await ctx.resume();
    await load([...p.lines.map((l) => l.clip), ...p.cues.flatMap((c) => c.parts)]);
  } catch (e) { buttons.disabled = false; say(`Could not load the audio. ${e.message}`); stop(); return; }
  buttons.disabled = false;
  if (mine !== token) return;
  origin = ctx.currentTime + 0.1 - from;
  room.gain.cancelScheduledValues(0); room.gain.value = 1;
  for (const l of p.lines) speak(l.clip, l.start, l.who, from);
  for (const c of p.cues) {
    c.parts.forEach((x) => speak(x, x.at, x.show ? 'B' : 'F', from));
    if (c.end > from) {
      room.gain.setTargetAtTime(DUCK, Math.max(ctx.currentTime, origin + c.start - 0.2), 0.07);
      room.gain.setTargetAtTime(1, origin + c.end, 0.1);
    }
  }
  playing = true; ended = false; $('play').textContent = 'Pause';
  requestAnimationFrame(frame);
}

function stop() { token++; if (playing) at = now(); playing = false; silence(); ctx?.suspend(); $('play').textContent = at > 0 ? 'Resume' : 'Play'; }
const now = () => Math.max(0, ctx.currentTime - origin);

function frame() {
  if (!playing) return;
  at = now();
  if (at >= p.total) { finish(); return; }
  draw(at); requestAnimationFrame(frame);
}

function draw(t) {
  const tv = $('tv'), cur = p.lines.findLast((l) => t >= l.start), saying = cur && t < cur.end;
  tv.classList.toggle('on', t > 0.05);
  tv.dataset.act = cur?.act ?? 'idle';
  tv.dataset.say = saying ? cur.who : '';
  const i = cur?.i ?? -1;
  tv.classList.toggle('hot', i >= 6 && i <= 11 && (i > 6 || !saying));
  tv.classList.toggle('away', (i === 8 && !saying) || i === 9);
  tv.classList.toggle('piled', i >= 3 && i <= 12);
  $('subs').textContent = $('subson').checked && saying ? cur.clip.text : '';
  const cue = p.cues.find((c) => t >= c.start - 0.15 && t <= c.end + 0.25);
  $('friend').classList.toggle('talk', !!cue);
  if (cue?.id !== $('bubble').dataset.id) {
    $('bubble').dataset.id = cue?.id ?? ''; $('bubble').hidden = !cue;
    if (cue) {
      $('bubble').textContent = '';
      for (const x of cue.parts) {
        const e = document.createElement(x.show ? 'em' : 'span'); e.textContent = x.text + ' '; e._at = x.at; $('bubble').append(e);
      }
    }
  }
  // Words appear as they are spoken, so a guess never shows its own answer.
  for (const e of $('bubble').children) e.style.visibility = t >= e._at - 0.1 ? '' : 'hidden';
  // Keep the word on screen for a moment after the friend explains it.
  const taught = p.cues.find((c) => c.kind === 'teach' && t >= c.start && t <= c.end + 1.5);
  const seen = lesson() && p.cues.findLast((c) => t >= c.start && t <= c.end + 1.2)?.parts.findLast((x) => x.show && t >= x.at);
  $('card').hidden = !taught && !seen;
  if (seen) { $('cardword').textContent = seen.text; $('cardroman').textContent = seen.roman; $('cardmean').textContent = ''; }
  if (taught) {
    const [w, roman] = content.langs[show()].words[taught.word];
    $('cardword').textContent = w; $('cardroman').textContent = show() === 'en' ? '' : roman;
    $('cardmean').textContent = content.langs[viewer()].words[taught.word][0];
  }
  if (document.activeElement !== $('seek') || playing) $('seek').value = t;
}

function finish() {
  playing = false; ended = true; at = 0; silence(); $('play').textContent = 'Watch again';
  draw(0); $('seek').value = p.total;
  if (show() === viewer()) return;
  $('recaptitle').textContent = lesson() ? 'Now you can say' : 'Words you picked up';
  if (lesson()) {
    $('recaplist').textContent = '';
    for (const c of lesson().can_say) {
      const li = document.createElement('li'), b = document.createElement('b');
      b.textContent = c.text; li.append(b, `${c.roman} · ${c.meaning}`); $('recaplist').append(li);
    }
    $('recap').hidden = false;
    return;
  }
  const n = heard(content, p, show());
  $('recaplist').textContent = '';
  for (const c of p.cues.filter((x) => x.kind === 'teach')) {
    const li = document.createElement('li'), b = document.createElement('b');
    b.textContent = content.langs[show()].words[c.word][0];
    const fact = p.cues.find((x) => x.kind === 'fact' && x.word === c.word);
    li.append(b, `${content.langs[viewer()].words[c.word][0]} · heard ${n[c.word]} times`);
    if (fact) { const f = document.createElement('p'); f.textContent = fact.parts[1].text; li.append(f); }
    $('recaplist').append(li);
  }
  $('recap').hidden = false;
}

function say(msg) { $('note').textContent = msg; $('note').hidden = !msg; }

function rebuild(reset) {
  p = plan(content, manifest, show(), viewer(), level(), lesson());
  $('seek').max = p.total; $('recap').hidden = true;
  $('offtitle').textContent = content.title;
  $('offsub').textContent = `Prototype · a short scene in ${content.langs[show()].name}`;
  const need = [...p.lines.map((l) => l.clip), ...p.cues.flatMap((c) => c.parts)];
  const missing = need.filter((c) => !c.src).length;
  say(show() === viewer() ? 'Your friend stays silent when the show is already in your language. Pick a different one.'
    : missing ? 'The voices are not recorded yet, so you will hear placeholder murmurs. The timing is estimated.' : '');
  const was = playing;
  if (reset) { at = 0; ended = false; }
  if (was) start(at); else { $('play').textContent = at > 0 ? 'Resume' : 'Play'; draw(at); }
}

$('play').onclick = () => { if (playing) stop(); else { $('recap').hidden = true; start(ended ? 0 : at); } };
$('show').onchange = () => rebuild(true);
$('viewer').onchange = () => rebuild(false);
document.querySelectorAll('[name=level]').forEach((e) => (e.onchange = () => rebuild(false)));
$('subson').onchange = () => draw(at);
$('seek').oninput = (e) => { at = +e.target.value; ended = false; $('recap').hidden = true; if (playing) start(at); else { draw(at); $('play').textContent = 'Resume'; } };
rebuild(true);
window.__sofa = { get state() { return { at, playing, ended, plan: p }; } };
