"""Build the Language Engine's word lists from English Wiktionary's translation tables. Needs the network; not run in CI.

    python tools/build_lexicon.py            # rewrites src/skillab_lingo/lexicon.json

Every content word in the file is a translation Wiktionary lists under the sense named here. The small lists of polite and
function words in CURATED are mine, and each one is kept only if Wiktionary has an entry for it in that language.
"""
from __future__ import annotations

import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src/skillab_lingo/lexicon.json"
API = "https://en.wiktionary.org/w/api.php?"
LANGS = {"hi": "hi", "es": "es", "ta": "ta", "bn": "bn", "cmn": "zh", "ar": "ar"}
SECTION = {"hi": "Hindi", "es": "Spanish", "ta": "Tamil", "bn": "Bengali", "zh": "Chinese", "ar": "Arabic"}

# catalogue search word: "page:Part of speech:regex on the sense" (several separated by ;). The sense keeps "table" a grid.
CONCEPTS = {
    # doing
    "write": "write:Verb:to form letters|author", "read": "read:Verb:look at|interpret", "review": "review:Verb:;review:Noun:",
    "check": "check:Verb:inspect|examin|verif;examine:Verb:;inspection:Noun:", "fix": "repair:Verb:;correct:Verb:;repair:Noun:act of", "translate": "translate:Verb:one language to;translation:Noun:",
    "summary": "summary:Noun:;summarize:Verb:", "explain": "explain:Verb:", "plan": "plan:Noun:;plan:Verb:design|intend|creat", "design": "design:Verb:;design:Noun:",
    "create": "create:Verb:", "build": "build:Verb:", "test": "test:Noun:;test:Verb:", "analyze": "analyze:Verb:;analysis:Noun:", "compare": "compare:Verb:",
    "edit": "edit:Verb:", "draw": "draw:Verb:picture|drawing", "calculate": "calculate:Verb:", "search": "search:Verb:;search:Noun:",
    "convert": "convert:Verb:", "prepare": "prepare:Verb:", "learn": "learn:Verb:", "teach": "teach:Verb:",
    # things
    "email": "e-mail:Noun:;email:Noun:", "letter": "letter:Noun:written message|written or printed", "message": "message:Noun:", "report": "report:Noun:information|account",
    "customer": "customer:Noun:patron|purchas|buy;client:Noun:customer|receiver", "function": "function:Noun:computing|routine", "error": "error:Noun:;mistake:Noun:",
    "bug": "bug:Noun:error|computing|software", "code": "code:Noun:computing|program|instructions", "program": "program:Noun:software|computing", "database": "database:Noun:",
    "spreadsheet": "spreadsheet:Noun:", "table": "table:Noun:grid|data|rows", "budget": "budget:Noun:", "price": "price:Noun:", "contract": "contract:Noun:agreement",
    "meeting": "meeting:Noun:gathering|assembl|event", "presentation": "presentation:Noun:audience|act of", "job": "job:Noun:", "interview": "interview:Noun:", "lesson": "lesson:Noun:",
    "teacher": "teacher:Noun:", "student": "student:Noun:", "exam": "examination:Noun:formal test|academic|test;exam:Noun:", "recipe": "recipe:Noun:", "travel": "travel:Noun:;trip:Noun:journey",
    "image": "image:Noun:", "photo": "photo:Noun:;photograph:Noun:", "video": "video:Noun:", "music": "music:Noun:", "article": "article:Noun:story|report|newspaper",
    "essay": "essay:Noun:", "story": "story:Noun:", "book": "book:Noun:", "website": "website:Noun:", "server": "server:Noun:comput|program", "network": "network:Noun:",
    "security": "security:Noun:", "password": "password:Noun:", "data": "data:Noun:", "diagram": "diagram:Noun:", "map": "map:Noun:", "invoice": "invoice:Noun:;bill:Noun:invoice",
    "tax": "tax:Noun:", "law": "law:Noun:", "health": "health:Noun:", "doctor": "doctor:Noun:physician", "exercise": "exercise:Noun:", "advertisement": "advertisement:Noun:",
    "sales": "sale:Noun:", "product": "product:Noun:", "company": "company:Noun:business|legal", "project": "project:Noun:", "task": "task:Noun:", "calendar": "calendar:Noun:",
    "document": "document:Noun:", "file": "file:Noun:comput|data|aggregation", "question": "question:Noun:", "answer": "answer:Noun:", "speech": "speech:Noun:", "news": "news:Noun:",
    "research": "research:Noun:", "architecture": "architecture:Noun:", "system": "system:Noun:", "language": "language:Noun:", "computer": "computer:Noun:",
    "complaint": "complaint:Noun:", "game": "game:Noun:", "marketing": "marketing:Noun:", "software": "software:Noun:", "business": "business:Noun:",
    "money": "money:Noun:", "week": "week:Noun:", "food": "food:Noun:", "history": "history:Noun:", "poem": "poem:Noun:", "song": "song:Noun:",
    # how people talk about their work (SkilLab-RAID's style labels)
    "date": "date:Noun:day|time", "name": "name:Noun:", "number": "number:Noun:", "short": "short:Adjective:", "colour": "color:Noun:", "red": "red:Adjective:;red:Noun:",
    "circle": "circle:Noun:", "line": "line:Noun:", "receipt": "receipt:Noun:", "twice": "twice:Adverb:;again:Adverb:", "ask": "ask:Verb:", "call": "call:Verb:",
    "stop": "stop:Verb:", "second": "second:Adjective:number|after|order", "third": "third:Adjective:", "cancel": "cancel:Verb:", "first": "first:Adjective:;first:Adverb:", "then": "then:Adverb:", "column": "column:Noun:", "list": "list:Noun:", "separate": "separate:Adjective:",
    "today": "today:Adverb:", "finished": "finished:Adjective:;ready:Adjective:", "total": "total:Noun:", "ledger": "ledger:Noun:", "calculator": "calculator:Noun:",
    "notebook": "notebook:Noun:", "phone": "telephone:Noun:;phone:Noun:", "pencil": "pencil:Noun:", "paper": "paper:Noun:", "pen": "pen:Noun:writing", "deadline": "deadline:Noun:",
}
POLITE = {"hello": "hello:Interjection:;good morning:Phrase:;good morning:Interjection:", "please": "please:Adverb:;please:Interjection:",
          "thanks": "thank you:Phrase:;thank you:Interjection:;thanks:Interjection:"}
NEGATION = {"no": "no:Particle:;no:Interjection:;not:Adverb:;never:Adverb:;without:Preposition:"}
FUNCTION = {w: f"{w}:{p}:" for w, p in (("for", "Preposition"), ("in", "Preposition"), ("on", "Preposition"), ("from", "Preposition"), ("with", "Preposition"),
            ("and", "Conjunction"), ("or", "Conjunction"), ("this", "Determiner"), ("that", "Determiner"), ("I", "Pronoun"), ("me", "Pronoun"), ("my", "Determiner"),
            ("you", "Pronoun"), ("a", "Article"), ("how", "Adverb"), ("what", "Pronoun"), ("we", "Pronoun"), ("he", "Pronoun"), ("she", "Pronoun"), ("they", "Pronoun"))}
# People other than the speaker. RAID uses them so "my brother uses Excel" is not taken for the speaker's own tool.
OTHERS = {w: f"{w}:Noun:" for w in ("brother", "sister", "husband", "wife", "son", "daughter", "friend", "boss", "father", "mother", "accountant")}
# Everyday words neither Wiktionary nor Wikidata has an entry for. These rest on my own knowledge, not on a source.
OWN = {"bn": {"customer": ["গ্রাহক", "ক্রেতা"], "meeting": ["বৈঠক", "মিটিং"], "check": ["যাচাই", "পরীক্ষা"]}, "ta": {"check": ["சரிபார்"], "summary": ["சுருக்கம்"]}}
OWN_POLITE = {"bn": ["কৃপা করে"]}
# Words Wiktionary's English page misses. Kept only if the word's own Wiktionary entry
# gives this meaning, or a Wikidata item in that language does (regex on the entry or the item's English label).
MORE = {
    "hi": "check=चेक:check|cheque;customer=क्लाइंट:client;review=समीक्षा:review|critic;code=कोड:code;list=सूची:list;total=कुल:total|sum;presentation=प्रस्तुति:present;compare=तुलना:compar;test=परीक्षण:test;convert=बदलना:change|convert;"
          "report=रिपोर्ट:report;meeting=बैठक:meeting;image=चित्र:picture|image;doctor=डॉक्टर:doctor;plan=योजना:plan;error=ग़लती:mistake|error;error=गलती:mistake|error|ग़लती;ledger=बही:ledger|account|book;"
          "notebook=कॉपी:notebook|copy;notebook=डायरी:diary;first=पहले:first|before;then=फिर:then|again;write=लिखना:write;email=ईमेल:e-?mail;function=फ़ंक्शन:function;summary=सारांश:summary;receipt=रसीद:receipt;check=जाँचना:check|examin|inspect",
    "es": "doctor=médico:doctor|physician;list=lista:list;receipt=recibo:receipt;ledger=libro:book|ledger;email=correo:mail;notebook=cuaderno:notebook;first=primero:first;then=luego:then|later;then=después:then|after;"
          "spreadsheet=hoja de cálculo:spreadsheet;separate=separado:separate",
    "ta": "report=அறிக்கை:report|statement;meeting=கூட்டம்:meeting|crowd;code=குறியீடு:code|symbol;message=செய்தி:news|message;summary=சுருக்கம்:summary|abridg|shrink|wrinkle;test=சோதனை:test;"
          "create=உருவாக்கு:create|form;story=கதை:story;photo=புகைப்படம்:photo;image=படம்:picture|image;essay=கட்டுரை:essay|article;article=கட்டுரை:essay|article;contract=ஒப்பந்தம்:contract|agreement;"
          "date=தேதி:date;recipe=செய்முறை:recipe|method|procedure;travel=பயணம்:travel|journey|trip;exam=தேர்வு:exam|select|test;file=கோப்பு:file;list=பட்டியல்:list;line=வரி:line;system=அமைப்பு:system|structure;"
          "game=விளையாட்டு:game|play;speech=பேச்சு:speech|talk;complaint=புகார்:complain;search=தேடு:search|seek;build=கட்டு:build|tie;short=குறுகிய:short|narrow;product=பொருள்:thing|product|meaning;"
          "check=சரிபார்:check|verif;budget=பட்ஜெட்:budget;first=முதலில்:first;then=பிறகு:then|after;total=மொத்தம்:total;column=நெடுவரிசை:column;notebook=குறிப்பேடு:notebook;design=வடிவமைப்பு:design",
    "bn": "customer=গ্রাহক:customer|client|subscriber|receiver;check=যাচাই:verif|check|test;fix=ঠিক:right|correct|ok;code=কোড:code;summary=সারাংশ:summary|gist;plan=পরিকল্পনা:plan;list=তালিকা:list;draw=আঁকা:draw;task=কাজ:work|job|task;total=মোট:total;"
          "function=ফাংশন:function;error=ভুল:mistake|error|wrong;separate=আলাদা:separate|different;first=প্রথমে:first;then=তারপর:then|after;ledger=খাতা:notebook|ledger|book;receipt=রসিদ:receipt;email=ইমেইল:e-?mail;"
          "email=ইমেল:e-?mail;presentation=উপস্থাপনা:present;edit=সম্পাদনা:edit;review=পর্যালোচনা:review",
    "zh": "list=清单:list;list=列表:list;receipt=收据:receipt;convert=转换:convert|chang|transform;review=审查:review|examin|investigat;fix=修复:repair|restore|fix;doctor=医生:doctor|physician;"
          "customer=客户:customer|client;plan=计划:plan;ledger=账本:account|ledger;first=首先:first;then=然后:then;email=邮件:mail;twice=两次:twice|two;report=报告:report;code=代码:code;function=函数:function;ledger=帐本:account|ledger",
    "ar": "error=أخطاء:plural|error;review=راجع:review|revis|check;review=مراجعة:review|revis;list=قائمة:list|menu;receipt=إيصال:receipt;doctor=طبيب:doctor|physician;write=كتابة:writ;create=إنشاء:creat|establish|found|construct|build;"
          "check=تحقق:verif|check|ascertain|realiz;email=إيميل:e-?mail;ledger=دفتر:notebook|register|book|ledger;first=أولا:first;then=ثم:then;customer=عميل:client|customer|agent;error=خطأ:mistake|error;code=كود:code",
}
# Forms of the words above that have no page of their own (a word plus its ending).
FORMS = {"bn": "একটি একটা আমাকে আমাদের", "hi": "उसमें इसमें रहा रही रहे गया आ जा रहे", "hi-Latn": "usme usmein isme ismein aa raha rahi rahe gaya bhai yaar"}
DROP = {"zh": {"好", "早", "否"}, "hi-Latn": {"saty", "salam", "ji nahin", "kabhi", "man", "mata", "ali", "path", "dam", "plain", "twice=phir"}, "es": {"sin-", "sen", "no pues"}, "ar": {"ما", "سلام"}, "hi": {"कभी", "सत्य", "twice=फिर"}}
CURATED = {
    "polite": {"hi": "कृपया धन्यवाद शुक्रिया नमस्ते नमस्कार प्लीज", "es": "hola gracias porfavor buenas", "ta": "தயவுசெய்து நன்றி வணக்கம்",
               "bn": "ধন্যবাদ নমস্কার হ্যালো", "zh": "请 請 谢谢 謝謝 你好 您好 麻烦 请问 多谢", "ar": "شكرا مرحبا رجاء أهلا"},
    "function": {
        "hi": "का की के को में से पर और या एक यह ये वह वो मैं मुझे मेरा मेरी मेरे हम हमें हमारा हमारी हमारे आप आपका तुम है हैं था हूँ हूं लिए कि जो तो भी ही ने क्या कैसे कर करें करो करना करने दें दो देना इस उस इन कुछ साथ",
        "es": "el la los las un una unos unas de del al y o que en con por para mi mis me yo tú tu su sus es son está están cómo qué este esta estos estas lo le se nos mí puedes podrías puede quiero necesito hay",
        "ta": "ஒரு என் எனக்கு நான் நாம் நாங்கள் இந்த அந்த இது அது மற்றும் அல்லது உள்ள என்ன எப்படி நீ நீங்கள் என்று",
        "bn": "এক এবং ও আর বা আমি আমার আমাকে আমরা এই ওই সেই এটা এটি জন্য জন্যে থেকে সঙ্গে সাথে কি কী কিভাবে তুমি আপনি করুন করো করতে করা দিন",
        "zh": "的 了 和 或 在 是 我 我们 你 您 这 那 一个 个 一 给 把 对 与 并 帮 帮助 吗 呢 吧 能 可以 会 要 想 请 有 为 怎么 如何 什么 封 份 一下 这个 那个 中 里",
        "ar": "في من على إلى عن مع و أو هذا هذه ذلك تلك أنا أنت نحن هو هي ما ماذا كيف هل لي أن التي الذي ثم كل"},
    "negation": {"hi": "नहीं मत ना बिना", "es": "no nunca sin tampoco jamás", "ta": "இல்லை வேண்டாம் இல்லாமல்", "bn": "না নেই নয় ছাড়া",
                 "zh": "不 没 没有 別 别 不是 从不", "ar": "لا لم ليس بدون لن ليست"},
    # Hindi in Latin letters has no Wiktionary section of its own: these only detect it, and each is the usual spelling of a word above
    "hinglish": {"hi": "mujhe mera meri mere mujhko hai hain nahi nahin kya kaise kyun kyon karo karna karne karke kar aur ke ki ka ko mein liye chahiye likho likhna likhne banao banana "
                 "banane dijiye do dena hum humein aap tum yeh ye woh wo ek kuch bhai batao samjhao samjhana madad kripya dhanyavaad shukriya namaste theek acha accha wala wali hota hoti tha thi raha rahi"}}


def get(titles: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for i in range(0, len(titles), 40):
        q = urllib.parse.urlencode({"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main", "format": "json", "titles": "|".join(titles[i:i + 40])})
        req = urllib.request.Request(API + q, headers={"User-Agent": "SkilLab-SKILLS lexicon builder (github.com/spiderth0n/SkilLab-SKILLS)"})
        for wait in (0, 5, 20):
            time.sleep(wait or 0.5)
            try:
                data = json.loads(urllib.request.urlopen(req, timeout=60).read())
                break
            except OSError:
                continue
        else:
            raise SystemExit("Wiktionary did not answer")
        back = {n["to"]: n["from"] for n in data["query"].get("normalized", [])}
        for p in data["query"]["pages"].values():
            if "revisions" in p:
                out[back.get(p["title"], p["title"])] = p["revisions"][0]["slots"]["main"]["*"]
    return out


def bare(word: str, code: str) -> str:
    w = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", word)
    w = unicodedata.normalize("NFC", re.sub(r"<[^>]*>|&lrm;|[\u200b-\u200f]", "", w)).strip(" .!?¡¿\u0964")
    if code == "ar":
        w = re.sub("[\u064b-\u0652\u0670\u0640]", "", w)
    return re.sub(r" (?:करना|করা)$", "", w)        # "translation do" -> "translation": the verb part carries no meaning


def tables(text: str, pos: str, sense: str) -> list[str]:
    """Translation tables of that part of speech whose sense matches, in page order. With no sense named: the first two."""
    m = re.search(r"(?ms)^==English==\s*$(.*?)(?=^==[^=]|\Z)", text)
    now, out, n = "", [], 0
    parts = r"(?m)^={3,5}(Verb|Noun|Adjective|Adverb|Interjection|Pronoun|Preposition|Conjunction|Determiner|Particle|Phrase|Article|Proper noun|Numeral|Prepositional phrase)={3,5}\s*$"
    for t in re.finditer(parts + r"|\{\{(trans-top[^\n]*)\}\}(.*?)(?=\{\{trans-(?:top|bottom)|\Z)", m[1] if m else text, re.S):
        if t[1]:
            now = t[1]
        elif now == pos:
            n += 1
            if re.search(sense, t[2], re.I) if sense else n <= 2:
                out.append(t[3])
    return out


def words_for(spec: str, pages: dict[str, str]) -> dict[str, dict[str, str]]:
    got: dict[str, dict[str, str]] = {c: {} for c in LANGS.values()}
    for one in spec.split(";"):
        page, pos, sense = one.split(":", 2)
        have: set[str] = set()      # one table per language: the first that has it
        for block in tables(pages.get(page, ""), pos, sense) + tables(pages.get(page + "/translations", ""), pos, sense):
            here: set[str] = set()
            for m in re.finditer(r"\{\{(?:t|t\+|tt|tt\+)\|(" + "|".join(LANGS) + r")\|([^{}|]+)((?:\|[^{}]*)?)\}\}", block):
                code = LANGS[m[1]]
                if code in have:
                    continue
                here.add(code)
                tr = re.search(r"\|tr=([^|]*)", m[3])
                for w in re.split(r"\s*/\s*|\s*／\s*", m[2]):
                    w = bare(w, code)
                    if w and len(w.split()) <= 3:
                        got[code].setdefault(w, tr[1] if tr else "")
            have |= here
    return got


CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहक़ख़ग़ज़ड़ढ़फ़".replace("\u093c", ""), ["k", "kh", "g", "gh", "n", "ch", "chh", "j", "jh", "n", "t", "th", "d", "dh", "n",
            "t", "th", "d", "dh", "n", "p", "ph", "b", "bh", "m", "y", "r", "l", "v", "sh", "sh", "s", "h"], strict=False))
NUKTA = {"क": "k", "ख": "kh", "ग": "g", "ज": "z", "ड": "r", "ढ": "rh", "फ": "f"}
VOWEL = dict(zip("अआइईउऊऋएऐओऔऑ", ["a", "a", "i", "i", "u", "u", "ri", "e", "ai", "o", "au", "o"], strict=True))
SIGN = dict(zip("ािीुूृेैोौॉ", ["a", "i", "i", "u", "u", "ri", "e", "ai", "o", "au", "o"], strict=True))


def wikidata(word: str, code: str, meaning: str) -> bool:
    """True when Wikidata has an item carrying this word in this language whose English label gives the meaning."""
    q = {"action": "wbsearchentities", "format": "json", "search": word, "language": code, "uselang": "en", "limit": "10"}
    time.sleep(0.3)
    req = urllib.request.Request("https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(q), headers={"User-Agent": "SkilLab-SKILLS lexicon builder"})
    hits = json.loads(urllib.request.urlopen(req, timeout=60).read()).get("search", [])
    return any(bare(h.get("match", {}).get("text", ""), code) == bare(word, code) and re.search(meaning, h.get("label", ""), re.I) for h in hits)


def simplified(words: list[str]) -> dict[str, str]:
    """Traditional to simplified Chinese, character by character, with OpenCC's table (Apache-2.0). Only read here, not shipped."""
    url = "https://raw.githubusercontent.com/BYVoid/OpenCC/master/data/dictionary/TSCharacters.txt"
    rows = urllib.request.urlopen(url, timeout=60).read().decode("utf-8").splitlines()
    table = {ln.split("\t")[0]: ln.split("\t")[1].split()[0] for ln in rows if "\t" in ln}
    return {w: "".join(table.get(c, c) for c in w) for w in words}


CONS = dict(zip("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहक़ख़ग़ज़ड़ढ़फ़".replace("\u093c", ""), ["k", "kh", "g", "gh", "n", "ch", "chh", "j", "jh", "n", "t", "th", "d", "dh", "n",
            "t", "th", "d", "dh", "n", "p", "ph", "b", "bh", "m", "y", "r", "l", "v", "sh", "sh", "s", "h"], strict=False))
NUKTA = {"क": "k", "ख": "kh", "ग": "g", "ज": "z", "ड": "r", "ढ": "rh", "फ": "f"}
VOWEL = dict(zip("अआइईउऊऋएऐओऔऑ", ["a", "a", "i", "i", "u", "u", "ri", "e", "ai", "o", "au", "o"], strict=True))
SIGN = dict(zip("ािीुूृेैोौॉ", ["a", "i", "i", "u", "u", "ri", "e", "ai", "o", "au", "o"], strict=True))


def latin(word: str) -> str:
    """Hindi as people type it in Latin letters: लिखना -> likhna. The unspoken "a" is dropped by the usual rule (between
    a vowel-consonant and a consonant-vowel, right to left, and at the end)."""
    out: list[list[str]] = []           # [sound, kind] with kind c, v or a (the inherent vowel)
    for w in unicodedata.normalize("NFD", word).split():
        now: list[list[str]] = []
        for ch in w:
            if ch == "\u093c" and now:
                now[-2][0] = NUKTA.get(now[-2][2], now[-2][0])
            elif ch in CONS:
                now += [[CONS[ch], "c", ch], ["a", "a", ""]]
            elif ch in SIGN and now:
                now[-1] = [SIGN[ch], "v", ""]
            elif ch == "\u094d" and now:
                now.pop()
            elif ch in VOWEL:
                now.append([VOWEL[ch], "v", ""])
            elif ch in "\u0902\u0901":
                now.append(["n", "c", ""])
        if len(now) > 2 and now[-1][1] == "a":
            now.pop()
        i = len(now) - 3
        while i >= 2:
            if now[i][1] == "a" and now[i - 1][1] == "c" and now[i - 2][1] != "c" and now[i + 1][1] == "c" and now[i + 2][1] != "c":
                del now[i]
                i -= 1
            i -= 1
        out += [*now, [" ", "", ""]]
    return "".join(x[0] for x in out).strip()


def main() -> int:
    groups = {"concepts": CONCEPTS, "polite": POLITE, "negation": NEGATION, "function": FUNCTION, "others": OTHERS}
    names = sorted({one.split(":")[0] for g in groups.values() for spec in g.values() for one in spec.split(";")})
    pages = get(names + [n + "/translations" for n in names])
    out = {"source": "English Wiktionary (en.wiktionary.org) translation tables, text under CC BY-SA 4.0, a few words checked against Wikidata (CC0); built by tools/build_lexicon.py",
           "languages": {}}
    data = {c: {"concepts": {}, "polite": [], "negation": [], "function": [], "others": []} for c in [*LANGS.values(), "hi-Latn"]}
    for group, specs in groups.items():
        for key, spec in specs.items():
            for code, ws in words_for(spec, pages).items():
                if group == "concepts":
                    if ws:
                        data[code]["concepts"][key] = list(ws)
                    if code == "hi":
                        lat = [x for x in dict.fromkeys(latin(w) for w in ws) if len(x) > 2]
                        if lat:
                            data["hi-Latn"]["concepts"][key] = lat
                else:
                    data[code][group] += ws
                    if code == "hi":
                        data["hi-Latn"][group] += [latin(w) for w in ws]
    dropped = []
    for group, by in CURATED.items():
        if group == "hinglish":
            continue
        for code, text in by.items():
            seen = get(text.split())
            for w in text.split():
                if code == "hi" and "==Hindi==" in seen.get(w, ""):
                    data["hi-Latn"][group].append(latin(w))
                if f"=={SECTION[code]}==" in seen.get(w, "") or f"=={SECTION[code]}==" in seen.get(unicodedata.normalize("NFD", w), ""):
                    data[code][group].append(w)
                else:
                    dropped.append(f"{code}:{w}")
    data["hi-Latn"]["markers"] = CURATED["hinglish"]["hi"].split()
    for code, text in MORE.items():
        rows = [re.fullmatch(r"(\w+)=([^:]+):(.*)", x) for x in text.split(";")]
        seen = get([r[2] for r in rows])
        for r in rows:
            own = re.search(rf"(?ms)^=={SECTION[code]}==\s*$(.*?)(?=^==[^=]|\Z)", seen.get(r[2], ""))
            if own and re.search(r[3], "\n".join(ln for ln in own[1].splitlines() if ln.startswith("#") or "soft redirect" in ln or "zh-see" in ln), re.I) or wikidata(r[2], code, r[3]):
                for c, w in [(code, r[2])] + ([("hi-Latn", latin(r[2]))] if code == "hi" else []):
                    have = data[c]["concepts"].setdefault(r[1], [])
                    if w not in have:
                        have.append(w)
            else:
                dropped.append(f"{code}:{r[2]}")
    for code, rows in OWN.items():
        for concept, words in rows.items():
            data[code]["concepts"].setdefault(concept, []).extend(words)
    for code, words in OWN_POLITE.items():
        data[code]["polite"] += words
    data["hi-Latn"]["negation"].append("nahi")      # how most people type it; the transliteration gives nahin
    for code, text in FORMS.items():
        data[code]["function"] += text.split()
    zh = data["zh"]
    lists = [*zh["concepts"].values(), zh["polite"], zh["negation"], zh["function"], zh["others"]]
    conv = simplified(sorted({w for ws in lists for w in ws}))
    for ws in lists:
        ws[:] = dict.fromkeys(x for w in ws for x in (conv[w], w))
    for code, d in data.items():
        for g in ("polite", "negation", "function", "others"):
            d[g] = sorted(set(d[g]) - {""} - DROP.get(code, set()))
        d["concepts"] = {k: left for k in CONCEPTS if (ws := d["concepts"].get(k)) and (left := [w for w in ws if not {w, f"{k}={w}"} & DROP.get(code, set())])}
    out["languages"] = data
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    print({c: len(d["concepts"]) for c, d in data.items()}, "dropped:", dropped)
    for c in CONCEPTS:
        gaps = [k for k, d in data.items() if c not in d["concepts"]]
        if gaps:
            print("no", c, gaps)
    return 0


if __name__ == "__main__":
    sys.exit(main())
