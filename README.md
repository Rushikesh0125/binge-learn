# Binge Learn (prototype)

> **This is a prototype.** It shows the idea on one short animated scene made for the purpose. The next step is to run it on a real film or episode.

You watch a show in a language you don't know. A friend on the sofa leans over and tells you what a word meant, in your language, in the gaps between lines. The show never pauses.

The demo is one short comic scene, *Just a Little Chilli*, in 11 languages: Tamil, Hindi, Telugu, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia and English. Any of them can be the show and any other can be the friend, which makes 110 pairs.

## How it works

- **The show's own voice says the word, then the friend explains it.** The two recordings are joined during playback, so 11 sets of recordings cover all 110 pairs, and no voice has to pronounce a language it isn't speaking.
- **The remarks form a curriculum.** `curriculum.py` reads the whole show before anyone watches. Code compares word forms to find patterns the script really contains (*pōdhum* "enough" and *pōdhumā?* "enough?"). A model explains them and plans varied remarks that build on each other, until the viewer can say something nobody in the show said. Code rejects a plan that teaches a word before it is heard, uses something not yet taught, repeats the same kind of remark twice running, or doesn't fit its gap. Curricula exist for a Tamil show with Hindi and English friends; other pairs use simpler built-in remarks.
- **It teaches, not just translates.** Once a word has been explained, the friend shares a fact about it the next time it comes up: *bas* means "enough", but also "only". Facts exist for Tamil, Hindi and English so far.
- **Shared words are noticed.** If the word sounds the same in both languages (paani in Hindi and Gujarati), the friend says so instead of translating it.
- **The friend never talks over dialogue.** `web/timeline.js` places each remark in a gap and drops any that doesn't fit. `tests/check.mjs` checks every pair at all three chattiness levels.

The thinking behind the teaching is in [TEACHING_PATTERN.md](TEACHING_PATTERN.md).

## Sarvam products used

| Product | Job |
|---|---|
| Bulbul (`bulbul:v4-flash`) | Every voice: grandmother, grandson and friend |
| Saaras (`saaras:v4`) | Listens back to each recording and flags ones that don't match the script |
| Sarvam-105B | Second opinion on the wording in each language |
| `glm5.3-flash`, served by Sarvam | Explains the patterns and plans the curriculum |

## Run it

Needs Python 3.9+, ffmpeg and Node 18+. There is nothing to install.

1. Copy `.env.example` to `.env` and add your Sarvam key. `.env` is git-ignored; never commit it.
2. `python build.py proof` for wording suggestions in `review/`. Nothing is changed automatically.
3. `python build.py voice` to record. Add codes such as `ta hi` to do only some languages. Unchanged clips are not recorded again.
4. `node tests/check.mjs` to confirm the real recordings still fit their gaps.
5. `python build.py listen` for `review/listen.csv`, worst matches first.
6. `python -m http.server 8123 --bind 127.0.0.1 --directory web`, then open http://localhost:8123

To draft a curriculum for a show and friend language, run `python curriculum.py ta hi`.

The `web` folder is a static site and contains no key, so any static host can serve it.

## Limits

- It works with this scene, not with any video.
- Curriculum plans are drafted by a model and then edited. `curriculum.py` writes drafts to `review/`; only edited plans go in `web/plans/`.
- The scripts were written by an AI model. A fluent speaker should check each language.
- It has not been shown to teach vocabulary. It is built on evidence that repetition helps and that speech over dialogue distracts.
