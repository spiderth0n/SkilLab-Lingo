# SkilLab-Lingo

I built Lingo for people who don't use AI and don't write English. It is SkilLab's Language Engine: it understands a request in the person's own language, cuts the greeting and the polite words, keeps their own keywords exactly as they wrote them, and passes the rest on. Nothing is turned into English on the way.

**Status: V2, on the branch `SkilLab-Lingo-V2`.** See the [branch model](https://github.com/spiderth0n/SkilLab/blob/SkilLabV2/docs/BRANCHES.md).

## Try it

~~~bash
git clone -b SkilLab-Lingo-V2 https://github.com/spiderth0n/SkilLab-Lingo.git
git clone -b SkilLab-SKILLS-V2 https://github.com/spiderth0n/SkilLab-SKILLS.git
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

On Windows, use a PowerShell virtual environment; see the [cross-platform installation guide](https://github.com/spiderth0n/SkilLab/blob/SkilLabV2/docs/INSTALL.md). Lingo has no Python dependencies, but it uses Polyglot and Skimmer from SkilLab-SKILLS because I didn't want second copies of them. It finds them in a SkilLab-SKILLS checkout next to it, in an installed SkilLab-Router, or where `SKILLAB_SKILLS_PATH` points.

## What happens to a request

1. **Understand.** Polyglot's detection names the language. I added what it can't tell apart, such as Hinglish (Hindi in Latin letters), and detection that separates Marathi from Hindi even though both use Devanagari.
2. **Route.** SkilLab's catalogue is in English, so a word list gives lookup words for the native ones (ग्राहक gives "customer"). They are only used to find a skill and never go into the request.
3. **Trim.** Skimmer cuts the greeting and the polite words, with a word list for that language. Everything else stays in order and unchanged.
4. **Push on.** The model gets the trimmed native words and is asked to answer in that language.

No model is called for any of this. Polyglot needs one call to turn the request into English and more to turn the answer back.

## Languages

On V2, Lingo handles Hindi (`hi`), Spanish (`es`), Tamil (`ta`), Arabic (`ar`), Bengali (`bn`), Gujarati (`gu`) and Marathi (`mr`) natively. English is supported for trimming. Hinglish (Hindi in Latin letters) is recognized and goes through Polyglot until it passes the Quality Gate. Chinese and other languages without an active pack also go through Polyglot, or through the unknown-language handler when detection finds no language.

| Language | Status | Alone (seeds 42, 43, 44) | Chained (seeds 42, 43, 44) |
|---|---|---|---|
| English | supported (trims only) | not scored | not scored |
| Hindi | supported | 100, 100, 100 | 100, 86.36, 86.36 (missed on seeds 43 and 44) |
| Spanish | supported | 100, 100, 100 | 100, 100, 100 |
| Tamil | supported (chain path by default) | 100, 100, 100 | 100, 100, 100 |
| Arabic | supported | 100, 100, 100 | 100, 100, 100 |
| Bengali | supported | 100, 100, 100 | 100, 100, 100 |
| Gujarati | supported (active pack) | 100, 100, 100 | 100, 100, 100 |
| Marathi | supported (active pack) | 100, 100, 100 | 100, 100, 100 |
| Hinglish | via Polyglot, with a note | 80 | 63.64 |
| Chinese and other languages Polyglot knows | via Polyglot | 65, 65, 65 (Chinese) | 77.27, 77.27, 77.27 (Chinese) |

These Quality Gate scores use `qwen2.5:1.5b` at temperature 0. The owner decided to keep Hindi supported even though Hindi chained missed 100 on two seeds in the earlier run; the earlier run also had Tamil alone at 85 on one seed, and Tamil has since reached 100 on every seed. Hinglish's word lists and transliteration pre-processor stay in the code, switched off for routing, until it reaches 100.

The same text doesn't always score the same on this setup, and the skill wording was rewritten many times, so treat these scores as tuned to these requests. The self-explain case scored 91.67, 100, 100 in the earlier run.

## Automatic language pack builder

The pack builder creates packs that detect, clean and trim a request, using Unicode script data and the [language registry](src/skillab_lingo/language_registry.json) of **437 languages** from CLDR/ISO-639 data, plus a local Ollama model. No per-language code is needed. The registry lists languages for which a pack can be built; it does not mean all 437 languages are active.

1. When the Router meets an unsupported language, it records a sample for the pack builder and sends that request to Polyglot. The sample is checked for prompt injection, personal details are removed, and at most 200 characters are kept.
2. A language seen three times (default; `SKILLAB_LINGO_AUTO_THRESHOLD`) is ready for batch building from the queue. You can also build any language directly.
3. A new pack becomes active only if it scores **100 alone and 100 chained** on every seed (42, 43, 44). Otherwise it stays on hold and its requests keep going to Polyglot. `--no-qg` creates a draft only.
4. An active pack can be proposed to core SkilLab-Lingo and SkilLab-SKILLS on `main`. Promotion opens pull requests and never merges them.

```bash
skillab-lingo pack registry --search Gujarati
skillab-lingo pack build gu
skillab-lingo pack batch --from-queue
skillab-lingo pack status mr
skillab-lingo pack promote gu --dry-run     # remove --dry-run to open the pull requests
```

Gujarati and Marathi are the first two packs; included packs are in [`src/skillab_lingo/packs/active/`](src/skillab_lingo/packs/active), and local builder state is in `~/.skillab/lingo-packs` or `SKILLAB_LINGO_PACKS_DIR`. Their first fully automatic drafts, written by the small `qwen2.5:1.5b` model, scored only 85 alone and 55 chained; they reached 100 after clean native language data was added. Fully hands-free pack writing therefore still needs a larger model.

## Where it plugs in

Set `SKILLAB_LANGUAGE_ENGINE=on`, or ask for it per request. It is off by default. Each repo has only a small hook, and the logic stays here.

| Part | What changes |
|---|---|
| [Router](https://github.com/spiderth0n/SkilLab-Router/tree/SkilLab-Router-V2) | `route --language-engine`: finds the skill from native words, sends the trimmed native request, answers in that language |
| Skimmer and P-Delay | Skimmer trims with the native word list. P-Delay runs after it as before |
| [RAID](https://github.com/spiderth0n/SkilLab-RAID/tree/SkilLab-RAID-V2) | `skillab-raid talk --language Hindi`: asks and listens in that language |
| [Ved](https://github.com/spiderth0n/SkilLab-Ved/tree/SkilLab-Ved-V2) | `ved interview --language Hindi` |
| Style-twin capture | Notices when a native prompt is set out with labels or a list |
| Polyglot | The fallback for other languages, or when Lingo is missing |

## Ways to use it

| Door | How |
|---|---|
| Command line | `skillab-lingo understand`, `detect`, `languages`, `pack`, `config`, `unknown`, `review-queue`, `review` |
| HTTP | `skillab-lingo serve`, then `POST /v1/understand`, `POST /v1/detect`, `POST /v1/unknown`, `GET /v1/languages` and `GET /v1/review-queue` on port 8792. Packs: `POST /v1/packs/build`, `POST /v1/packs/batch`, `POST /v1/packs/promote`, `GET /v1/packs/status`, `GET /v1/packs/registry` |
| MCP | `skillab-lingo mcp`: 9 tools on Lingo's own MCP server — `lingo_understand`, `lingo_detect`, `lingo_languages`, `lingo_unknown`, `lingo_review_queue`, `lingo_pack_build`, `lingo_pack_batch`, `lingo_pack_status`, `lingo_pack_promote` |
| Python | `from skillab_lingo import understand`; packs: `from skillab_lingo import build_pack, build_batch, pack_status, promote_pack` |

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

`tests/test_full_chain.py` takes a Hindi speaker from the interview to the VM. It needs Ved, RAID, Router, Firebox and root SkilLab, and is skipped without them. CI runs it on the V2 branches as well as main and V1.

## Licence

The code is MIT, see [LICENSE](LICENSE). The word list `lexicon.json` comes from Wiktionary and is CC BY-SA 4.0, see [NOTICE](NOTICE).
