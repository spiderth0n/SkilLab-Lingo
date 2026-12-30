# SkilLab-Lingo

I built Lingo for people who don't use AI and don't write English. It is SkilLab's Language Engine: it understands a request in the person's own language, cuts the greeting and the polite words, keeps their own keywords exactly as they wrote them, and passes the rest on. Nothing is turned into English on the way.

**Status: V1, on the branch `SkilLab-Lingo-V1`.**

## Try it

~~~bash
git clone -b SkilLab-Lingo-V1 https://github.com/spiderth0n/SkilLab-Lingo.git
git clone -b SkilLab-SKILLS-V1 https://github.com/spiderth0n/SkilLab-SKILLS.git
pip install -e SkilLab-Lingo
skillab-lingo understand "कृपया मेरे ग्राहक के लिए इनवॉइस बनाओ। धन्यवाद!"
~~~

It prints:

~~~text
Language: Hindi
यह प्रॉम्प्ट इस्तेमाल किया जाएगा: मेरे ग्राहक के लिए इनवॉइस बनाओ।
Left out: कृपया, धन्यवाद
Your keywords: ग्राहक, इनवॉइस, बनाओ
~~~

Lingo has no Python dependencies, but it uses Polyglot and Skimmer from SkilLab-SKILLS because I didn't want second copies of them. It finds them in a SkilLab-SKILLS checkout next to it, in an installed SkilLab-Router, or where `SKILLAB_SKILLS_PATH` points.

## What happens to a request

1. **Understand.** Polyglot's detection names the language. I added what it can't tell apart, such as Hinglish (Hindi in Latin letters).
2. **Route.** SkilLab's catalogue is in English, so a word list gives lookup words for the native ones (ग्राहक gives "customer"). They are only used to find a skill and never go into the request.
3. **Trim.** Skimmer cuts the greeting and the polite words, with a word list for that language. Everything else stays in order and unchanged.
4. **Push on.** The model gets the trimmed native words and is asked to answer in that language.

No model is called for any of this. Polyglot needs one call to turn the request into English and more to turn the answer back.

## Languages

Support per language, with the latest Quality Gate scores (the run after the third fix, qwen2.5:1.5b, temperature 0; a language passes only at 100 on every seed):

| Language | Status | Alone (seeds 42, 43, 44) | Chained (seeds 42, 43, 44) |
|---|---|---|---|
| English | supported (trims only) | not scored | not scored |
| Hindi | supported | 100, 100, 100 | 100, 86.36, 86.36 (missed on seeds 43 and 44) |
| Spanish | supported | 100, 100, 100 | 100, 100, 100 |
| Tamil | supported (chain path by default) | 85, 100, 100 (missed on seed 42) | 100, 100, 100 |
| Arabic | supported | 100, 100, 100 | 100, 100, 100 |
| Bengali | unsupported until it passes: detected, routed by Polyglot | 75, 100, 100 | 77.27, 77.27, 77.27 |
| Hinglish | unsupported until it passes: detected, routed by Polyglot | 75, 75, 75 | 68.18, 77.27, 77.27 |
| Chinese and every other language Polyglot knows | via Polyglot | 65, 65, 65 (Chinese) | 77.27, 77.27, 77.27 (Chinese) |

The owner decided to treat Hindi and Tamil as supported even though each missed 100 on one seed in one mode: Hindi chained scored 100, 86.36, 86.36, and Tamil alone scored 85, 100, 100. Bengali and Hinglish are recognized by detection, but the Language Engine does not route them natively: the request goes to Polyglot, and the reply starts with a note saying so. Their word lists and the transliteration pre-processor stay in the code, switched off for routing, so they can come back once they pass. The rubric inputs for all six languages are unchanged.

The same text doesn't always score the same on this setup, and the skill wording was rewritten many times, so treat these scores as tuned to these requests. The self-explain case scored 91.67, 100, 100 in that run.

## Where it plugs in

Set `SKILLAB_LANGUAGE_ENGINE=on`, or ask for it per request. It is off by default. Each repo has only a small hook, and the logic stays here.

| Part | What changes |
|---|---|
| [Router](https://github.com/spiderth0n/SkilLab-Router/tree/SkilLab-Router-V1) | `route --language-engine`: finds the skill from native words, sends the trimmed native request, answers in that language |
| Skimmer and P-Delay | Skimmer trims with the native word list. P-Delay runs after it as before |
| [RAID](https://github.com/spiderth0n/SkilLab-RAID/tree/SkilLab-RAID-V1) | `skillab-raid talk --language Hindi`: asks and listens in that language |
| [Ved](https://github.com/spiderth0n/SkilLab-Ved/tree/SkilLab-Ved-V1) | `ved interview --language Hindi` |
| Style-twin capture | Notices when a native prompt is set out with labels or a list |
| Polyglot | The fallback for other languages, or when Lingo is missing |

## Ways to use it

| Door | How |
|---|---|
| Command line | `skillab-lingo understand`, `detect`, `languages`, `config`, `unknown`, `review-queue` |
| HTTP | `skillab-lingo serve`, then `POST /v1/understand`, `POST /v1/detect`, `POST /v1/unknown` and `GET /v1/review-queue` on port 8792 |
| MCP | `skillab-lingo mcp`: `lingo_understand`, `lingo_detect`, `lingo_languages`, `lingo_unknown`, `lingo_review_queue` |
| Python | `from skillab_lingo import understand` |

The HTTP server listens on this machine only. For any other address you have to set `SKILLAB_LINGO_KEY`. Understand and detect store nothing.

When detection finds no language, the [unknown-language handler](skills/unknown-language-handler/SKILL.md) does not guess: it flags the text and saves a sample of at most 200 characters to a local review queue (`~/.skillab/lingo/review-queue.jsonl`, or `SKILLAB_LINGO_REVIEW_QUEUE`), keeping up to 500 samples. Only text that looks like an injection attempt goes to MalSkill instead.

## The word lists

`tools/build_lexicon.py` builds `lexicon.json` from the translation tables of English Wiktionary, and checks some words against Wikidata. Where those had gaps I added words myself. They are listed in that file as `OWN` and `OWN_POLITE`, so you can see which ones have no source. The interview lines in `interview.json` are also mine.

**No native speaker has checked either.** If a line sounds wrong in your language, please open an issue.

## What I haven't tested

- A real person, or real speech. The chain test uses Ved's interview code with typed Hindi.
- A real VM. The chain test uses Firebox's fake backend.
- How good a model's answers are in each language. That depends on the model.

One gap I know of: in Spanish, "usa la calculadora" can mean "he uses it" with nobody named. Lingo can't tell, so it counts that as something the person said about themselves.

## Tests

~~~bash
pip install -e ".[dev]"
pytest
~~~

`tests/test_full_chain.py` takes a Hindi speaker from the interview to the VM. It needs Ved, RAID, Router, Firebox and root SkilLab, and is skipped without them. CI runs it on the V1 branches.

## Licence

The code is MIT, see [LICENSE](LICENSE). The word list `lexicon.json` comes from Wiktionary and is CC BY-SA 4.0, see [NOTICE](NOTICE).
