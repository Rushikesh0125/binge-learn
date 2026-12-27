"""Reads a whole show, finds what it can teach, and plans the friend's remarks so they build on each other.

  python curriculum.py ta hi      show in Tamil, friend speaks Hindi -> web/plans/ta_hi.json

1. FIND: code compares word forms across the whole script, then a model explains what each change does.
2. PLAN: it places varied remarks in the gaps, each building on what the viewer already met.
3. CHECK: code rejects anything the show doesn't support and sends the reasons back for another try.
"""
import json, os, re, sys, unicodedata
import build
from build import CONTENT, WEB, REVIEW

MOVES = {
    "catch": "give the meaning of something just heard, tied to what is happening",
    "crack": "point out the small piece that makes a pattern work",
    "guess": "ask what a character is about to say; a line right after this gap must contain the answer",
    "swap": "put a word the viewer already met into a pattern they already met, making something new",
    "contrast": "compare two things the viewer has heard, or with the viewer's own language",
    "culture": "how people really use it: tone, slang, other meanings, when it is rude or sweet",
    "callback": "react using a word the viewer already knows, without explaining it again",
    "say": "hand the viewer a moment to say it themselves",
}
INTRO, NEEDS = {"catch", "crack", "culture", "contrast"}, {"guess", "swap", "callback", "say"}
EDGE = 0.8  # silence kept around a remark
MODEL = "glm5.3-flash"  # served by Sarvam; explained the grammar more accurately than sarvam-105b in our test


def room(after, viewer):
    """Characters that fit in the gap, from the speaking rates measured on our own recordings."""
    return int((CONTENT["scene"][after]["pause"] - EDGE) * (15 if viewer == "en" else 13))


def evidence(show):
    """Words that repeat, and words that share a stem but change their ending."""
    seen = {}
    for i, line in enumerate(CONTENT["langs"][show]["lines"]):
        for w in re.findall(r"[^\s,.!?।…]+", line.lower()):
            seen.setdefault(w, []).append(i)
    families = []
    for a in sorted(seen):
        kin = [b for b in seen if b != a and len(os.path.commonprefix([a, b])) >= max(3, min(len(a), len(b)) - 1)]
        if kin and not any(a in f for f in families):
            families.append([a, *kin])
    return ("WORDS THAT CHANGE THEIR ENDING\n" + "\n".join("- " + " ~ ".join(f"{w} (lines {seen[w]})" for w in f) for f in families)
            + "\nWORDS HEARD MORE THAN ONCE\n" + "\n".join(f"- {w}: lines {n}" for w, n in seen.items() if len(n) > 1))
S, I = {"type": "string"}, {"type": "integer"}


def obj(**p):
    return {"type": "object", "additionalProperties": False, "required": list(p), "properties": p}


def arr(x):
    return {"type": "array", "items": x}


def norm(t):
    return "".join(c for c in unicodedata.normalize("NFC", t.lower()) if unicodedata.category(c)[0] in "LMN")


def ask(prompt, schema, history=()):
    msgs = [{"role": "user", "content": prompt}, *history]
    r = build.post("/v2/chat/completions", {
        "model": MODEL, "messages": msgs, "max_tokens": 8000, "reasoning_effort": "low", "temperature": 0.5,
        "response_format": {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}})
    raw = r["choices"][0]["message"].get("content") or ""
    try:
        return json.loads(raw), raw
    except ValueError:
        return None, raw


def script(show, viewer=None):
    out = []
    for i, (sc, text) in enumerate(zip(CONTENT["scene"], CONTENT["langs"][show]["lines"])):
        who = {"G": "Grandma", "B": "Grandson"}[sc["who"]]
        out.append(f"{i} | {who} | {text} | {sc['en']}")
        if viewer and sc["pause"] >= 2.4:
            out.append(f"   >> GAP after line {i}: room for at most {room(i, viewer)} characters")
    return "\n".join(out)


FOUND = obj(items=arr(obj(id=S, kind={"type": "string", "enum": ["word", "pattern", "phrase"]}, form=S, meaning_en=S,
                          how_it_works=S, examples=arr(obj(line=I, exact=S)), usefulness=I)))
PLAN = obj(can_say_after=arr(S), moves=arr(obj(
    after=I, move={"type": "string", "enum": list(MOVES)}, items=arr(S),
    say=arr(obj(lang={"type": "string", "enum": ["show", "friend"]}, text=S)),
    answer_line=I, reaction_to=S, english=S)))


def check_items(items, show):
    lines, bad = CONTENT["langs"][show]["lines"], []
    for it in items:
        if not it["examples"]:
            bad.append(f"{it['id']}: no examples")
        for e in it["examples"]:
            if not 0 <= e["line"] < len(lines) or not norm(e["exact"]) or norm(e["exact"]) not in norm(lines[e["line"]]):
                bad.append(f"{it['id']}: '{e['exact']}' is not in line {e['line']}")
        if it["kind"] == "pattern" and len({norm(e["exact"]) for e in it["examples"]}) < 2:
            bad.append(f"{it['id']}: a pattern needs two different examples from the show")
    return bad


def check_plan(p, items, show, viewer):
    L, scene, bad = CONTENT["langs"][show]["lines"], CONTENT["scene"], []
    ids, met, last, used = {i["id"] for i in items}, set(), None, set()
    script_of = lambda t: {unicodedata.name(c, "?").split()[0] for c in t if unicodedata.category(c) == "Lo"}
    show_script, friend_script = script_of("".join(L)), script_of("".join(CONTENT["langs"][viewer]["lines"]))
    for m in sorted(p["moves"], key=lambda m: m["after"]):
        a, tag = m["after"], f"after {m['after']} ({m['move']})"
        if not 0 <= a < len(scene) or scene[a]["pause"] < 2.4:
            bad.append(f"{tag}: there is no gap there"); continue
        if a in used:
            bad.append(f"{tag}: that gap already has a remark")
        used.add(a)
        if m["move"] == last:
            bad.append(f"{tag}: same move twice in a row, vary it")
        last = m["move"]
        if not m["items"] or set(m["items"]) - ids:
            bad.append(f"{tag}: unknown items {sorted(set(m['items']) - ids)}")
        if m["move"] in NEEDS and set(m["items"]) - met:
            bad.append(f"{tag}: uses {sorted(set(m['items']) - met)} before the viewer has been taught it")
        heard = {i["id"] for i in items if any(e["line"] <= a for e in i["examples"])}
        if set(m["items"]) - heard:
            bad.append(f"{tag}: items {sorted(set(m['items']) - heard)} have not been heard in the show yet")
        shown = [x["text"] for x in m["say"] if x["lang"] == "show"]
        if m["move"] in ("catch", "crack", "swap", "say", "contrast") and not shown:
            bad.append(f"{tag}: the show-language word must be its own part with lang show, in its own script")
        if m["move"] == "swap" and shown and all(norm(t) in norm(" ".join(L)) for t in shown):
            bad.append(f"{tag}: {shown} is already said in the show; build something nobody says")
        if m["move"] in INTRO:
            met |= set(m["items"])
        n = sum(len(x["text"]) for x in m["say"])
        if n > room(a, viewer):
            bad.append(f"{tag}: {n} characters, only {room(a, viewer)} fit")
        if not any(x["lang"] == "friend" for x in m["say"]):
            bad.append(f"{tag}: the friend says nothing")
        for x in m["say"]:
            if x["lang"] == "friend" and re.search(r"['\"‘’“”]", x["text"]):
                bad.append(f"{tag}: no quotation marks in friend parts; if you quoted a show-language word, move it to its own show part: {x['text']}")
            got, want = script_of(x["text"]), show_script if x["lang"] == "show" else friend_script
            if show_script != friend_script and got - want:
                bad.append(f"{tag}: part marked {x['lang']} is written in the wrong script: {x['text']}")
            if re.search(r"[A-Za-z]", x["text"]) and (show if x["lang"] == "show" else viewer) != "en":
                bad.append(f"{tag}: no Latin letters allowed: {x['text']}")
            if x["lang"] == "show" and m["move"] not in ("swap", "say") and not any(norm(x["text"]) in norm(l) for l in L[:a + 1]):
                bad.append(f"{tag}: '{x['text']}' has not been heard in the show yet")
        if m["move"] == "guess":
            if not a < m["answer_line"] <= a + 2 or m["answer_line"] >= len(L):
                bad.append(f"{tag}: answer_line must be one of the next two lines")
            else:
                ans = norm(L[m["answer_line"]])
                if not any(norm(e["exact"]) in ans for it in items if it["id"] in m["items"] for e in it["examples"]):
                    bad.append(f"{tag}: line {m['answer_line']} does not contain any of its items")
    gaps = sum(s["pause"] >= 2.4 for s in scene)
    if len({m["move"] for m in p["moves"]}) < 4:
        bad.append("use at least 4 different moves")
    if not gaps - 4 <= len(p["moves"]) <= gaps - 1:
        bad.append(f"use between {gaps - 4} and {gaps - 1} remarks, leaving at least one gap silent")
    return bad


def rounds(name, prompt, schema, checker, tries=4):
    history, best = [], None
    for n in range(tries):
        data, raw = ask(prompt, schema, history)
        bad = checker(data) if data else ["the answer was not complete JSON; be shorter"]
        print(f"  {name}, try {n + 1}: {len(bad)} problems" + "".join(f"\n     - {b}" for b in bad))
        if data and (best is None or len(bad) < len(best[1])):
            best = data, bad
        if not bad:
            break
        history = [{"role": "assistant", "content": raw or "{}"},
                   {"role": "user", "content": "Fix these problems and return the whole corrected JSON:\n- " + "\n- ".join(bad)}]
    return best


def main(show, viewer):
    SN, VN = CONTENT["langs"][show]["name"], CONTENT["langs"][viewer]["name"]
    print(f"{SN} show, {VN} friend")
    cache = REVIEW / f"items_{show}.json"
    REVIEW.mkdir(exist_ok=True)
    found = (json.loads(cache.read_text(encoding="utf-8")), []) if cache.exists() else rounds("find", f"""You are an expert {SN} linguist and teacher. Below is a complete show. Each row: line number | speaker | {SN} | English.

{script(show)}

{evidence(show)}

List the 5 to 7 things this show can teach a complete beginner so that they can SPEAK afterwards.
- Prefer things that come back several times, and small grammar patterns that let someone build new sentences: question endings, polite or casual forms, how to ask for or refuse something.
- For a pattern, compare the changed endings above, look at the English of both lines, and say what the change does. Include every real pattern they show. Punctuation is not grammar. It needs at least two different examples.
- "exact" must be copied letter for letter from that line. Never invent an example.
- how_it_works: one plain English sentence. usefulness: 1 to 5.""", FOUND, lambda d: check_items(d["items"], show))
    items, bad = found
    cache.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    broken = {b.split(":")[0] for b in bad}
    items = [i for i in items["items"] if i["id"] not in broken]

    moves = "\n".join(f"- {k}: {v}" for k, v in MOVES.items())
    plan, bad = rounds("plan", f"""You write the lines of a funny friend sitting on the sofa next to someone who knows no {SN}. The friend speaks {VN}. The show never pauses; the friend only talks in the marked gaps.

THE SHOW. Each row: line number | speaker | {SN} | English
{script(show, viewer)}

WHAT IT CAN TEACH
{json.dumps(items, ensure_ascii=False)}

Plan the friend's remarks so that by the end the viewer can say new things in {SN} that nobody in the show said. Remarks must build on each other: later ones use what earlier ones taught. Pick moments because the scene makes them perfect, not at regular intervals, and don't follow a formula.

KINDS OF REMARK
{moves}

RULES
- "after" is the line number of the gap. One remark per gap. Leave at least one gap silent, where the scene is funnier without talk.
- "say" is a list of short spoken parts in order. {SN} words go in their own part with lang "show", in {SN} script. Everything else is lang "friend", in natural spoken {VN} and {VN} script. No Latin letters unless that language is English.
- NEVER spell a {SN} word in {VN} letters, not even a suffix. Always split it out: friend part, show part, friend part. Example: [show: word] [friend: means this!]. No quotation marks.
- Stay under the character limit of the gap, counting all parts.
- When teaching a pattern, say plainly what the small change does, so the viewer could apply it to another word.
- React to the scene like a friend, casual and warm, never like a teacher. No "today we learn".
- items: ids from the list above. guess: set answer_line to the line that answers it. Otherwise answer_line is -1.
- Something must be introduced with catch, crack, contrast or culture before guess, swap, callback or say may use it.
- swap must build a word or sentence that nobody in the show says.
- Only teach something after it has been heard in the show.
- Never use the same kind twice in a row, and use at least 4 kinds. The last remark should let the viewer speak.
- reaction_to: what in the scene triggers it. english: the whole remark in English.
- can_say_after: 3 to 5 {SN} sentences the viewer could now say.""", PLAN, lambda d: check_plan(d, items, show, viewer))
    plan["moves"].sort(key=lambda m: m["after"])
    out = {"show": show, "viewer": viewer, "items": items, "problems": bad, "reviewed": False, **plan}
    REVIEW.mkdir(exist_ok=True)
    (REVIEW / f"plan_{show}_{viewer}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for i in items:
        print(f"  ITEM {i['id']} [{i['kind']}] {i['form']} = {i['meaning_en']} | {i['how_it_works']} | {[(e['line'], e['exact']) for e in i['examples']]}")
    for m in plan["moves"]:
        print(f"  {m['after']:>2} {m['move']:<8} {' / '.join(x['text'] for x in m['say'])}\n       {m['english']}  <- {m['reaction_to']}")
    print("  CAN SAY:", plan["can_say_after"])


if __name__ == "__main__":
    if len(sys.argv) != 3 or any(c not in CONTENT["langs"] for c in sys.argv[1:]) or sys.argv[1] == sys.argv[2]:
        sys.exit(__doc__)
    build.KEY = build.key()
    main(*sys.argv[1:])
