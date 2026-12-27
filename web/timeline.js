// Pure timing logic, shared by the browser player and tests/check.mjs.
export const LEAD = 0.35;        // silence after a line before the friend speaks
export const TAIL = 0.35;        // silence after the friend before the next line
export const SPLICE = 0.12;      // between the show's word and the friend's words
export const MIN_QUIET = 3;      // seconds between one remark ending and the next starting
export const DUCK = 0.35;        // room-sound level under a remark (about -9 dB)

const graphemes = (t) => [...t.normalize('NFC')].filter((c) => /\p{L}|\p{N}/u.test(c)).length;
export const estimate = (t) => +(0.35 + graphemes(t) * 0.085).toFixed(2);

const clip = (manifest, key, text) => {
  const c = manifest.clips?.[key];
  return { key, text, src: c?.src ?? null, dur: c?.dur ?? estimate(text) };
};

export const showClip = (roman) => `s_${roman.replace(/^[?!]+|[?!]+$/g, '').replaceAll(', ', '_').replaceAll(' ', '_')}`;

// A curriculum: remarks planned across the whole show, each building on earlier ones.
function planned(lesson, lines, content, manifest, show, viewer, level) {
  const cues = [], dropped = [];
  for (const m of lesson.moves.filter((x) => x.level <= level)) {
    const line = lines[m.after];
    let at = line.end + LEAD;
    const start = at, parts = [];
    m.say.forEach((x, n) => {
      if (x.lang === 'pause') { at += x.sec; return; }
      const isShow = x.lang === 'show';
      const key = isShow ? `${show}/${showClip(x.roman)}` : `${viewer}/p_${show}_${m.after}_${n}`;
      const c = clip(manifest, key, x.text);
      parts.push({ ...c, at, show: isShow, roman: x.roman });
      at += c.dur + SPLICE;
    });
    const end = parts.at(-1).at + parts.at(-1).dur;
    if (end + TAIL > line.gapEnd + 1e-6) { dropped.push({ id: `${m.move}_${m.after}`, why: `too long by ${(end + TAIL - line.gapEnd).toFixed(2)}s` }); continue; }
    cues.push({ id: `${m.move}_${m.after}`, kind: m.move, word: null, same: false, start, end, parts, line: m.after });
  }
  return { cues, dropped };
}

export function plan(content, manifest, show, viewer, level, lesson = null) {
  const S = content.langs[show], V = content.langs[viewer];
  let t = 1.2;
  const lines = content.scene.map((sc, i) => {
    const c = clip(manifest, `${show}/l${i}`, S.lines[i]);
    const line = { i, who: sc.who, act: sc.act, en: sc.en, start: t, end: t + c.dur, clip: c };
    t = line.end + sc.pause;
    line.gapEnd = t;
    return line;
  });

  if (lesson) return { lines, total: t, ...planned(lesson, lines, content, manifest, show, viewer, level) };

  const cues = [], dropped = [];
  // Teaching remarks claim their gaps first; recalls and reactions take what is left.
  const order = { teach: 0, fact: 1, recall: 2, react: 3 };
  const wanted = content.cues.filter((c) => c.level <= level)
    .sort((a, b) => order[a.kind] - order[b.kind] || a.after - b.after);

  for (const c of wanted) {
    if (show === viewer) { dropped.push({ id: c.id, why: 'same language' }); continue; }
    const line = lines[c.after];
    const shared = c.word && S.words[c.word][2] === V.words[c.word][2];
    const same = c.kind === 'teach' && shared;
    const fact = c.kind === 'fact' ? S.facts?.[c.word]?.[viewer] : null;
    if (c.kind === 'fact' && (shared || !fact)) { dropped.push({ id: c.id, why: shared ? 'word is shared' : 'no fact written' }); continue; }
    const parts = [];
    if (c.word) parts.push({ ...clip(manifest, `${show}/w_${c.word}`, S.words[c.word][0]), show: true });
    const rid = same ? 'same' : c.id;
    parts.push(fact ? clip(manifest, `${viewer}/f_${show}_${c.word}`, fact) : clip(manifest, `${viewer}/r_${rid}`, V.r[rid]));
    const dur = parts.reduce((a, p) => a + p.dur, 0) + SPLICE * (parts.length - 1);
    const start = line.end + LEAD, end = start + dur;

    let why = null;
    if (end + TAIL > line.gapEnd + 1e-6) why = `too long by ${(end + TAIL - line.gapEnd).toFixed(2)}s`;
    else if (cues.some((o) => start < o.end + MIN_QUIET && o.start < end + MIN_QUIET)) why = 'too close to another remark';
    else if ((c.kind === 'recall' || c.kind === 'fact') && !cues.some((o) => o.kind === 'teach' && o.word === c.word)) why = 'word was never explained';
    if (why) { dropped.push({ id: c.id, why }); continue; }

    let at = start;
    for (const p of parts) { p.at = at; at += p.dur + SPLICE; }
    cues.push({ id: c.id, kind: c.kind, word: c.word, same, start, end, parts, line: c.after });
  }
  cues.sort((a, b) => a.start - b.start);
  return { lines, cues, dropped, total: t };
}

// How often the viewer hears each taught word, from the actors and the friend.
export function heard(content, p, show, until = Infinity) {
  const out = {};
  for (const [id, [text]] of Object.entries(content.langs[show].words)) {
    // Compare a stem, so an inflected form ("is it enough?") still counts.
    const stem = text.toLowerCase().normalize('NFC').slice(0, Math.max(2, Math.ceil(text.length * 0.7)));
    let n = 0;
    for (const l of p.lines) if (l.end <= until) n += l.clip.text.toLowerCase().normalize('NFC').split(stem).length - 1;
    for (const c of p.cues) if (c.word === id && c.end <= until) n++;
    out[id] = n;
  }
  return out;
}
