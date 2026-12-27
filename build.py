"""Makes and checks the voices with Sarvam. Standard library plus ffmpeg only.

  python build.py voice  [ta hi ...]   text to speech (bulbul:v4-flash) -> web/audio, web/manifest.json
  python build.py listen [ta hi ...]   transcribe the clips (saaras:v4) and compare -> review/listen.csv
  python build.py proof  [ta hi ...]   second opinion on the text (sarvam-105b)     -> review/proof_*.json

No codes means every language. The key is read from SARVAM_API_KEY or a local .env file.
"""
import base64, csv, difflib, hashlib, json, os, pathlib, subprocess, sys, tempfile, time, unicodedata, uuid
import urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent
WEB, REVIEW = ROOT / "web", ROOT / "review"
API = "https://api.sarvam.ai"
WORKERS = 5  # stays well under Sarvam's 150 requests a minute for speech
CONTENT = json.loads((WEB / "content.json").read_text(encoding="utf-8"))


def key():
    k = os.environ.get("SARVAM_API_KEY", "")
    env = ROOT / ".env"
    if not k and env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith("SARVAM_API_KEY="):
                k = line.split("=", 1)[1].strip().strip("\"'")
    if not k:
        sys.exit("No key found. Copy .env.example to .env and put your Sarvam key in it.")
    return k


def post(path, body, ctype="application/json"):
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    for attempt in range(5):
        req = urllib.request.Request(API + path, data, {"api-subscription-key": KEY, "Content-Type": ctype,
                                                         "User-Agent": "sofa-friend/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:400]
            if e.code in (429, 500, 502, 503) and attempt < 4:
                time.sleep(2 ** attempt * 2)
                continue
            sys.exit(f"Sarvam returned {e.code} for {path}: {detail}")
        except urllib.error.URLError as e:
            if attempt == 4:
                sys.exit(f"Could not reach Sarvam: {e.reason}")
            time.sleep(2 ** attempt)


def clips(code):
    """Every (name, text, role) to record for one language."""
    L = CONTENT["langs"][code]
    for i, text in enumerate(L["lines"]):
        yield f"l{i}", text, CONTENT["scene"][i]["who"]
    for w, (text, *_) in L["words"].items():
        yield f"w_{w}", text + "!", "B"
    for r, text in L["r"].items():
        yield f"r_{r}", text, "F"
    for show, S in CONTENT["langs"].items():
        for w, by_viewer in S.get("facts", {}).items():
            if code in by_viewer:
                yield f"f_{show}_{w}", by_viewer[code], "F"
    done = set()
    for p in sorted((WEB / "plans").glob("*_*.json")):
        plan = json.loads(p.read_text(encoding="utf-8"))
        for m in plan["moves"]:
            for n, x in enumerate(m["say"]):
                if x["lang"] == "pause" or plan["show" if x["lang"] == "show" else "viewer"] != code:
                    continue
                name = f"s_{x['roman'].strip('?!').replace(', ', '_').replace(' ', '_')}" if x["lang"] == "show" else f"p_{plan['show']}_{m['after']}_{n}"
                if name not in done:
                    done.add(name)
                    yield name, x["text"], "B" if x["lang"] == "show" else "F"


STYLE = {"G": {"pace": 0.95, "temperature": 0.8}, "B": {"pace": 1.05, "temperature": 0.9}, "F": {"pace": 1.05, "temperature": 0.7}}
TRIM = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.03"


def record(job):
    """Record one clip and return its manifest entry."""
    code, name, body, h = job
    out = WEB / "audio" / code / f"{name}.mp3"
    wav = base64.b64decode(post("/text-to-speech", body)["audios"][0])
    with tempfile.TemporaryDirectory() as d:
        src = pathlib.Path(d) / "in.wav"
        src.write_bytes(wav)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af",
                        f"{TRIM},areverse,{TRIM},areverse,loudnorm=I=-18:TP=-2", "-ar", "24000", "-ac", "1",
                        "-b:a", "64k", str(out)], check=True)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                               check=True, capture_output=True, text=True).stdout)
    return f"{code}/{name}", {"src": f"audio/{code}/{name}.mp3", "dur": round(dur, 3), "h": h}


def voice(codes):
    path = WEB / "manifest.json"
    man = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"clips": {}}
    for code in codes:
        L, jobs = CONTENT["langs"][code], []
        (WEB / "audio" / code).mkdir(parents=True, exist_ok=True)
        for name, text, role in clips(code):
            body = {"text": text, "language_code": L["tts"], "model": "bulbul:v4-flash", "speaker": L["cast"][role],
                    "speech_sample_rate": 24000, "output_audio_codec": "wav", **STYLE[role]}
            h = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:12]
            if man["clips"].get(f"{code}/{name}", {}).get("h") != h or not (WEB / "audio" / code / f"{name}.mp3").exists():
                jobs.append((code, name, body, h))
        with ThreadPoolExecutor(WORKERS) as pool:
            for cid, entry in pool.map(record, jobs):
                man["clips"][cid] = entry
                path.write_text(json.dumps(man, indent=1), encoding="utf-8")
        print(f"{L['name']}: {len(jobs)} new clips")
    print("Next: node tests/check.mjs, then python build.py listen")


def norm(t):
    return "".join(c for c in unicodedata.normalize("NFC", t.lower()) if unicodedata.category(c)[0] in "LMN")


def hear(job):
    """Transcribe one clip and score it against the script."""
    code, name, text, src = job
    b = uuid.uuid4().hex
    fields = {"model": "saaras:v4", "mode": "verbatim", "language_code": CONTENT["langs"][code]["tts"]}
    body = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
    body += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="a.mp3"\r\nContent-Type: audio/mpeg\r\n\r\n').encode()
    body += (WEB / src).read_bytes() + f"\r\n--{b}--\r\n".encode()
    got = post("/speech-to-text", body, f"multipart/form-data; boundary={b}").get("transcript") or ""
    return [code, name, round(difflib.SequenceMatcher(None, norm(text), norm(got)).ratio(), 2), text, got]


def listen(codes):
    man = json.loads((WEB / "manifest.json").read_text(encoding="utf-8"))["clips"]
    REVIEW.mkdir(exist_ok=True)
    jobs = [(c, n, t, man[f"{c}/{n}"]["src"]) for c in codes for n, t, _ in clips(c) if f"{c}/{n}" in man]
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(hear, jobs))
    for code in codes:
        mine = [r[2] for r in rows if r[0] == code]
        if mine:
            print(f"{CONTENT['langs'][code]['name']}: average match {sum(mine) / len(mine):.0%}, {sum(m < .7 for m in mine)} to check by ear")
    rows.sort(key=lambda r: r[2])
    with open(REVIEW / "listen.csv", "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([["language", "clip", "match", "written", "heard"], *rows])


def proof(codes):
    REVIEW.mkdir(exist_ok=True)
    en = CONTENT["langs"]["en"]
    s = {"type": "string"}
    item = {"type": "object", "additionalProperties": False, "required": ["id", "problem", "suggestion"],
            "properties": {"id": s, "problem": s, "suggestion": s}}
    schema = {"type": "object", "additionalProperties": False, "required": ["issues"],
              "properties": {"issues": {"type": "array", "items": item}}}
    for code in codes:
        if code == "en":
            continue
        L = CONTENT["langs"][code]
        text = [f"l{i} | {a} | {b}" for i, (a, b) in enumerate(zip(en["lines"], L["lines"]))]
        text += [f"{k} | {en['r'][k]} | {v}" for k, v in L["r"].items()]
        msg = (f"You are a native {L['name']} script editor. Each row is: id | English meaning | {L['name']} line. Rows l0-l13 are a comic "
               "scene: a grandmother keeps feeding her grandson. The other rows are a friend's casual remarks while watching; the teach_ rows "
               f"follow directly after a foreign word. List only real problems: wrong meaning, grammar, spelling, or unnatural spoken {L['name']}. "
               "Return an empty list if there are none.\n\n" + "\n".join(text))
        r = post("/v2/chat/completions", {"model": "sarvam-105b", "messages": [{"role": "user", "content": msg}], "max_tokens": 4000,
                 "reasoning_effort": "low", "temperature": 0.2,
                 "response_format": {"type": "json_schema", "json_schema": {"name": "issues", "strict": True, "schema": schema}}})
        raw = r["choices"][0]["message"].get("content") or ""
        (REVIEW / f"proof_{code}.json").write_text(raw, encoding="utf-8")
        try:
            print(f"{L['name']}: {len(json.loads(raw)['issues'])} suggestions")
        except (ValueError, KeyError):
            print(f"{L['name']}: no usable answer, run this language again")


if __name__ == "__main__":
    cmds = {"voice": voice, "listen": listen, "proof": proof}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds:
        sys.exit(__doc__)
    codes = sys.argv[2:] or list(CONTENT["langs"])
    bad = [c for c in codes if c not in CONTENT["langs"]]
    if bad:
        sys.exit(f"Unknown language: {', '.join(bad)}")
    KEY = key()
    cmds[sys.argv[1]](codes)
