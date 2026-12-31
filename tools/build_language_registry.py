#!/usr/bin/env python3
"""Generate src/skillab_lingo/language_registry.json (320+ world languages + Unicode script spans).

Standard library only. Script spans are derived dynamically from Python's unicodedata
so the pack builder scales to 300+ languages with zero hand-coded character tables.
"""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "skillab_lingo" / "language_registry.json"

# Unicode script token -> canonical script name used in SkilLab
SCRIPT_PREFIXES: dict[str, str] = {
    "LATIN": "Latin",
    "DEVANAGARI": "Devanagari",
    "GUJARATI": "Gujarati",
    "BENGALI": "Bengali",
    "TAMIL": "Tamil",
    "TELUGU": "Telugu",
    "KANNADA": "Kannada",
    "MALAYALAM": "Malayalam",
    "GURMUKHI": "Gurmukhi",
    "ORIYA": "Oriya",
    "SINHALA": "Sinhala",
    "ARABIC": "Arabic",
    "HEBREW": "Hebrew",
    "SYRIAC": "Syriac",
    "THAANA": "Thaana",
    "CYRILLIC": "Cyrillic",
    "GREEK": "Greek",
    "ARMENIAN": "Armenian",
    "GEORGIAN": "Georgian",
    "CJK": "Han",
    "HIRAGANA": "Kana",
    "KATAKANA": "Kana",
    "HANGUL": "Hangul",
    "THAI": "Thai",
    "LAO": "Lao",
    "MYANMAR": "Myanmar",
    "KHMER": "Khmer",
    "TIBETAN": "Tibetan",
    "ETHIOPIC": "Ethiopic",
    "TIFINAGH": "Tifinagh",
    "CHEROKEE": "Cherokee",
    "CANADIAN": "Canadian_Aboriginal",
    "MONGOLIAN": "Mongolian",
    "JAVANESE": "Javanese",
    "SUNDANESE": "Sundanese",
    "BALINESE": "Balinese",
    "OL CHIKI": "Ol_Chiki",
    "MEETEI MAYEK": "Meetei_Mayek",
    "BATAK": "Batak",
    "NKO": "NKo",
    "ADLAM": "Adlam",
    "VAI": "Vai",
    "BAMUM": "Bamum",
    "OSMANYA": "Osmanya",
    "COPTIC": "Coptic",
    "GLAGOLITIC": "Glagolitic",
}

RTL_SCRIPTS = {"Arabic", "Hebrew", "Syriac", "Thaana", "NKo", "Adlam"}
SPACELESS_SCRIPTS = {"Han", "Kana", "Thai", "Lao", "Myanmar", "Khmer", "Tibetan"}


def compute_script_spans() -> dict[str, list[list[int]]]:
    """Derive contiguous Unicode letter codepoint spans per script from unicodedata."""
    by_script: dict[str, list[int]] = {}
    for cp in range(0x0041, 0x2FA20):
        ch = chr(cp)
        cat = unicodedata.category(ch)
        if not cat.startswith(("L", "M")):
            continue
        name = unicodedata.name(ch, "")
        if not name:
            continue
        matched = None
        for prefix, script in SCRIPT_PREFIXES.items():
            if name.startswith(prefix + " ") or name == prefix:
                matched = script
                break
        if matched:
            by_script.setdefault(matched, []).append(cp)

    spans: dict[str, list[list[int]]] = {}
    for script, cps in sorted(by_script.items()):
        cps.sort()
        merged: list[list[int]] = []
        for cp in cps:
            # Merge small gaps (<= 16) within the same script block to keep JSON compact
            if merged and cp - merged[-1][1] <= 16:
                merged[-1][1] = cp
            else:
                merged.append([cp, cp])
        # Keep up to top 8 widest spans per script
        merged.sort(key=lambda s: -(s[1] - s[0]))
        spans[script] = sorted(merged[:8])
    return spans


# Compact CLDR/ISO-639 catalog: (code, name, script) — 325+ world languages
CATALOG: list[tuple[str, str, str]] = [
    # Major & South Asian languages
    ("en", "English", "Latin"), ("hi", "Hindi", "Devanagari"), ("hi-Latn", "Hinglish", "Latin"),
    ("mr", "Marathi", "Devanagari"), ("gu", "Gujarati", "Gujarati"), ("bn", "Bengali", "Bengali"),
    ("ta", "Tamil", "Tamil"), ("te", "Telugu", "Telugu"), ("kn", "Kannada", "Kannada"),
    ("ml", "Malayalam", "Malayalam"), ("pa", "Punjabi", "Gurmukhi"), ("or", "Odia", "Oriya"),
    ("as", "Assamese", "Bengali"), ("ur", "Urdu", "Arabic"), ("ne", "Nepali", "Devanagari"),
    ("si", "Sinhala", "Sinhala"), ("sa", "Sanskrit", "Devanagari"), ("ks", "Kashmiri", "Arabic"),
    ("sd", "Sindhi", "Arabic"), ("kok", "Konkani", "Devanagari"), ("mai", "Maithili", "Devanagari"),
    ("bho", "Bhojpuri", "Devanagari"), ("doi", "Dogri", "Devanagari"), ("mni", "Manipuri", "Meetei_Mayek"),
    ("sat", "Santali", "Ol_Chiki"), ("brx", "Bodo", "Devanagari"), ("mag", "Magahi", "Devanagari"),
    ("hne", "Chhattisgarhi", "Devanagari"), ("awa", "Awadhi", "Devanagari"), ("raj", "Rajasthani", "Devanagari"),
    ("mwr", "Marwari", "Devanagari"), ("gom", "Goan Konkani", "Devanagari"), ("new", "Newari", "Devanagari"),
    ("tcy", "Tulu", "Kannada"), ("bh", "Bihari", "Devanagari"), ("dv", "Divehi", "Thaana"),
    ("dz", "Dzongkha", "Tibetan"), ("bo", "Tibetan", "Tibetan"), ("pnb", "Western Punjabi", "Arabic"),
    ("skr", "Saraiki", "Arabic"), ("bal", "Balochi", "Arabic"), ("brh", "Brahui", "Arabic"),
    ("hno", "Northern Hindko", "Arabic"), ("khw", "Khowar", "Arabic"), ("scl", "Shina", "Arabic"),
    ("syl", "Sylheti", "Bengali"), ("ctg", "Chittagonian", "Bengali"), ("rhg", "Rohingya", "Arabic"),
    ("bfy", "Bagheli", "Devanagari"), ("bns", "Bundeli", "Devanagari"), ("bgc", "Haryanvi", "Devanagari"),
    ("gbm", "Garhwali", "Devanagari"), ("kfy", "Kumaoni", "Devanagari"), ("xnr", "Kangri", "Devanagari"),
    ("kfr", "Kachchi", "Gujarati"), ("bhb", "Bhili", "Devanagari"), ("gon", "Gondi", "Devanagari"),
    ("kru", "Kurukh", "Devanagari"), ("unr", "Mundari", "Devanagari"), ("hoc", "Ho", "Latin"),
    ("kha", "Khasi", "Latin"), ("lus", "Mizo", "Latin"), ("grt", "Garo", "Latin"),
    # European languages (Latin, Cyrillic, Greek, etc.)
    ("es", "Spanish", "Latin"), ("fr", "French", "Latin"), ("de", "German", "Latin"),
    ("pt", "Portuguese", "Latin"), ("it", "Italian", "Latin"), ("nl", "Dutch", "Latin"),
    ("pl", "Polish", "Latin"), ("ro", "Romanian", "Latin"), ("cs", "Czech", "Latin"),
    ("sk", "Slovak", "Latin"), ("hu", "Hungarian", "Latin"), ("sv", "Swedish", "Latin"),
    ("no", "Norwegian", "Latin"), ("nb", "Norwegian Bokmal", "Latin"), ("nn", "Norwegian Nynorsk", "Latin"),
    ("da", "Danish", "Latin"), ("fi", "Finnish", "Latin"), ("et", "Estonian", "Latin"),
    ("lv", "Latvian", "Latin"), ("lt", "Lithuanian", "Latin"), ("is", "Icelandic", "Latin"),
    ("fo", "Faroese", "Latin"), ("ga", "Irish", "Latin"), ("gd", "Scottish Gaelic", "Latin"),
    ("cy", "Welsh", "Latin"), ("br", "Breton", "Latin"), ("kw", "Cornish", "Latin"),
    ("gv", "Manx", "Latin"), ("eu", "Basque", "Latin"), ("ca", "Catalan", "Latin"),
    ("gl", "Galician", "Latin"), ("ast", "Asturian", "Latin"), ("oc", "Occitan", "Latin"),
    ("co", "Corsican", "Latin"), ("sc", "Sardinian", "Latin"), ("scn", "Sicilian", "Latin"),
    ("nap", "Neapolitan", "Latin"), ("vec", "Venetian", "Latin"), ("lmo", "Lombard", "Latin"),
    ("pms", "Piedmontese", "Latin"), ("fur", "Friulian", "Latin"), ("rm", "Romansh", "Latin"),
    ("lb", "Luxembourgish", "Latin"), ("fy", "Western Frisian", "Latin"), ("nds", "Low German", "Latin"),
    ("gsw", "Swiss German", "Latin"), ("bar", "Bavarian", "Latin"), ("ksh", "Colognian", "Latin"),
    ("vls", "West Flemish", "Latin"), ("li", "Limburgish", "Latin"), ("wa", "Walloon", "Latin"),
    ("hr", "Croatian", "Latin"), ("bs", "Bosnian", "Latin"), ("sl", "Slovenian", "Latin"),
    ("sq", "Albanian", "Latin"), ("mt", "Maltese", "Latin"), ("hsb", "Upper Sorbian", "Latin"),
    ("dsb", "Lower Sorbian", "Latin"), ("csb", "Kashubian", "Latin"), ("szl", "Silesian", "Latin"),
    ("se", "Northern Sami", "Latin"), ("smj", "Lule Sami", "Latin"), ("sma", "Southern Sami", "Latin"),
    ("smn", "Inari Sami", "Latin"), ("sms", "Skolt Sami", "Latin"), ("krl", "Karelian", "Latin"),
    ("vep", "Veps", "Latin"), ("vot", "Votic", "Latin"), ("liv", "Livonian", "Latin"),
    ("la", "Latin", "Latin"), ("eo", "Esperanto", "Latin"), ("ia", "Interlingua", "Latin"),
    ("ie", "Interlingue", "Latin"), ("io", "Ido", "Latin"), ("vo", "Volapuk", "Latin"),
    ("ru", "Russian", "Cyrillic"), ("uk", "Ukrainian", "Cyrillic"), ("be", "Belarusian", "Cyrillic"),
    ("bg", "Bulgarian", "Cyrillic"), ("sr", "Serbian", "Cyrillic"), ("mk", "Macedonian", "Cyrillic"),
    ("rue", "Rusyn", "Cyrillic"), ("cu", "Church Slavic", "Cyrillic"), ("el", "Greek", "Greek"),
    ("hy", "Armenian", "Armenian"), ("ka", "Georgian", "Georgian"), ("xmf", "Mingrelian", "Georgian"),
    ("lzz", "Laz", "Latin"), ("ab", "Abkhazian", "Cyrillic"), ("os", "Ossetic", "Cyrillic"),
    ("ce", "Chechen", "Cyrillic"), ("inh", "Ingush", "Cyrillic"), ("av", "Avaric", "Cyrillic"),
    ("lez", "Lezghian", "Cyrillic"), ("kbd", "Kabardian", "Cyrillic"), ("ady", "Adyghe", "Cyrillic"),
    ("krc", "Karachay-Balkar", "Cyrillic"), ("kum", "Kumyk", "Cyrillic"), ("nog", "Nogai", "Cyrillic"),
    ("dar", "Dargwa", "Cyrillic"), ("lbe", "Lak", "Cyrillic"), ("tab", "Tabassaran", "Cyrillic"),
    # Turkic, Uralic, Caucasian, Central & North Asian
    ("tr", "Turkish", "Latin"), ("az", "Azerbaijani", "Latin"), ("azb", "South Azerbaijani", "Arabic"),
    ("tk", "Turkmen", "Latin"), ("uz", "Uzbek", "Latin"), ("kk", "Kazakh", "Cyrillic"),
    ("ky", "Kyrgyz", "Cyrillic"), ("tt", "Tatar", "Cyrillic"), ("ba", "Bashkir", "Cyrillic"),
    ("cv", "Chuvash", "Cyrillic"), ("sah", "Yakut", "Cyrillic"), ("tyv", "Tuvinian", "Cyrillic"),
    ("alt", "Southern Altai", "Cyrillic"), ("kjh", "Khakas", "Cyrillic"), ("kaa", "Kara-Kalpak", "Latin"),
    ("crh", "Crimean Tatar", "Latin"), ("gag", "Gagauz", "Latin"), ("ug", "Uyghur", "Arabic"),
    ("tg", "Tajik", "Cyrillic"), ("mn", "Mongolian", "Cyrillic"), ("bua", "Buriat", "Cyrillic"),
    ("xal", "Kalmyk", "Cyrillic"), ("kv", "Komi", "Cyrillic"), ("koi", "Komi-Permyak", "Cyrillic"),
    ("udm", "Udmurt", "Cyrillic"), ("mhr", "Eastern Mari", "Cyrillic"), ("mrj", "Western Mari", "Cyrillic"),
    ("myv", "Erzya", "Cyrillic"), ("mdf", "Moksha", "Cyrillic"), ("yrk", "Nenets", "Cyrillic"),
    ("kca", "Khanty", "Cyrillic"), ("mns", "Mansi", "Cyrillic"), ("ckt", "Chukchi", "Cyrillic"),
    # Middle Eastern & North African
    ("ar", "Arabic", "Arabic"), ("fa", "Persian", "Arabic"), ("ps", "Pashto", "Arabic"),
    ("he", "Hebrew", "Hebrew"), ("yi", "Yiddish", "Hebrew"), ("lad", "Ladino", "Latin"),
    ("ku", "Kurdish", "Latin"), ("ckb", "Central Kurdish", "Arabic"), ("kmr", "Northern Kurdish", "Latin"),
    ("sdh", "Southern Kurdish", "Arabic"), ("zza", "Zaza", "Latin"), ("glk", "Gilaki", "Arabic"),
    ("mzn", "Mazanderani", "Arabic"), ("lrc", "Northern Luri", "Arabic"), ("syr", "Syriac", "Syriac"),
    ("arc", "Aramaic", "Syriac"), ("aii", "Assyrian Neo-Aramaic", "Syriac"), ("cop", "Coptic", "Coptic"),
    ("ber", "Berber", "Tifinagh"), ("tzm", "Central Atlas Tamazight", "Tifinagh"), ("kab", "Kabyle", "Latin"),
    ("shi", "Tachelhit", "Latin"), ("rif", "Tarifit", "Latin"), ("arz", "Egyptian Arabic", "Arabic"),
    ("ary", "Moroccan Arabic", "Arabic"), ("apc", "Levantine Arabic", "Arabic"), ("afb", "Gulf Arabic", "Arabic"),
    ("acm", "Mesopotamian Arabic", "Arabic"), ("aeb", "Tunisian Arabic", "Arabic"), ("arq", "Algerian Arabic", "Arabic"),
    ("ars", "Najdi Arabic", "Arabic"), ("apd", "Sudanese Arabic", "Arabic"), ("acw", "Hijazi Arabic", "Arabic"),
    # East & Southeast Asian
    ("zh", "Chinese", "Han"), ("yue", "Cantonese", "Han"), ("wuu", "Wu Chinese", "Han"),
    ("nan", "Min Nan Chinese", "Han"), ("hak", "Hakka Chinese", "Han"), ("gan", "Gan Chinese", "Han"),
    ("hsn", "Xiang Chinese", "Han"), ("cdo", "Min Dong Chinese", "Han"), ("lzh", "Literary Chinese", "Han"),
    ("ja", "Japanese", "Kana"), ("ryu", "Okinawan", "Kana"), ("ain", "Ainu", "Kana"),
    ("ko", "Korean", "Hangul"), ("jje", "Jeju", "Hangul"), ("vi", "Vietnamese", "Latin"),
    ("th", "Thai", "Thai"), ("lo", "Lao", "Lao"), ("my", "Burmese", "Myanmar"),
    ("km", "Khmer", "Khmer"), ("shn", "Shan", "Myanmar"), ("mnw", "Mon", "Myanmar"),
    ("ksw", "S'gaw Karen", "Myanmar"), ("kac", "Kachin", "Latin"), ("cnh", "Hakha Chin", "Latin"),
    ("hmn", "Hmong", "Latin"), ("ium", "Iu Mien", "Latin"), ("za", "Zhuang", "Latin"),
    ("nod", "Northern Thai", "Thai"), ("tts", "Northeastern Thai", "Thai"), ("sou", "Southern Thai", "Thai"),
    ("id", "Indonesian", "Latin"), ("ms", "Malay", "Latin"), ("jv", "Javanese", "Latin"),
    ("su", "Sundanese", "Latin"), ("mad", "Madurese", "Latin"), ("min", "Minangkabau", "Latin"),
    ("ban", "Balinese", "Latin"), ("bug", "Buginese", "Latin"), ("ace", "Achinese", "Latin"),
    ("bbc", "Batak Toba", "Latin"), ("bjn", "Banjar", "Latin"), ("mak", "Makasar", "Latin"),
    ("gor", "Gorontalo", "Latin"), ("sas", "Sasak", "Latin"), ("tet", "Tetum", "Latin"),
    ("tl", "Tagalog", "Latin"), ("fil", "Filipino", "Latin"), ("ceb", "Cebuano", "Latin"),
    ("ilo", "Iloko", "Latin"), ("hil", "Hiligaynon", "Latin"), ("war", "Waray", "Latin"),
    ("bik", "Bikol", "Latin"), ("pam", "Pampanga", "Latin"), ("pag", "Pangasinan", "Latin"),
    ("mrw", "Maranao", "Latin"), ("mdh", "Maguindanaon", "Latin"), ("tsg", "Tausug", "Latin"),
    ("iba", "Iban", "Latin"), ("dtp", "Kadazan Dusun", "Latin"), ("ch", "Chamorro", "Latin"),
    # Sub-Saharan African
    ("sw", "Swahili", "Latin"), ("am", "Amharic", "Ethiopic"), ("ti", "Tigrinya", "Ethiopic"),
    ("om", "Oromo", "Latin"), ("so", "Somali", "Latin"), ("aa", "Afar", "Latin"),
    ("sid", "Sidamo", "Latin"), ("wal", "Wolaytta", "Latin"), ("gez", "Geez", "Ethiopic"),
    ("ha", "Hausa", "Latin"), ("yo", "Yoruba", "Latin"), ("ig", "Igbo", "Latin"),
    ("ff", "Fulah", "Latin"), ("fuv", "Nigerian Fulfulde", "Latin"), ("wo", "Wolof", "Latin"),
    ("bm", "Bambara", "Latin"), ("dyu", "Dyula", "Latin"), ("man", "Mandingo", "Latin"),
    ("nqo", "NKo", "NKo"), ("snk", "Soninke", "Latin"), ("sus", "Susu", "Latin"),
    ("men", "Mende", "Latin"), ("tem", "Timne", "Latin"), ("kri", "Krio", "Latin"),
    ("ak", "Akan", "Latin"), ("tw", "Twi", "Latin"), ("fat", "Fanti", "Latin"),
    ("ee", "Ewe", "Latin"), ("fon", "Fon", "Latin"), ("gaa", "Ga", "Latin"),
    ("dag", "Dagbani", "Latin"), ("mos", "Mossi", "Latin"), ("kcg", "Tyap", "Latin"),
    ("tiv", "Tiv", "Latin"), ("ibb", "Ibibio", "Latin"), ("efi", "Efik", "Latin"),
    ("bin", "Bini", "Latin"), ("kr", "Kanuri", "Latin"), ("pcm", "Nigerian Pidgin", "Latin"),
    ("ln", "Lingala", "Latin"), ("kg", "Kongo", "Latin"), ("lua", "Luba-Lulua", "Latin"),
    ("lu", "Luba-Katanga", "Latin"), ("rw", "Kinyarwanda", "Latin"), ("rn", "Rundi", "Latin"),
    ("lg", "Ganda", "Latin"), ("nyn", "Nyankole", "Latin"), ("cgg", "Chiga", "Latin"),
    ("teo", "Teso", "Latin"), ("ach", "Acoli", "Latin"), ("luo", "Luo", "Latin"),
    ("ki", "Kikuyu", "Latin"), ("kam", "Kamba", "Latin"), ("mer", "Meru", "Latin"),
    ("kln", "Kalenjin", "Latin"), ("mas", "Masai", "Latin"), ("luy", "Luyia", "Latin"),
    ("ny", "Nyanja", "Latin"), ("tum", "Tumbuka", "Latin"), ("bem", "Bemba", "Latin"),
    ("loz", "Lozi", "Latin"), ("toi", "Tonga (Zambia)", "Latin"), ("sn", "Shona", "Latin"),
    ("nd", "North Ndebele", "Latin"), ("nr", "South Ndebele", "Latin"), ("zu", "Zulu", "Latin"),
    ("xh", "Xhosa", "Latin"), ("ss", "Swati", "Latin"), ("st", "Southern Sotho", "Latin"),
    ("tn", "Tswana", "Latin"), ("nso", "Northern Sotho", "Latin"), ("ts", "Tsonga", "Latin"),
    ("ve", "Venda", "Latin"), ("af", "Afrikaans", "Latin"), ("hz", "Herero", "Latin"),
    ("ng", "Ndonga", "Latin"), ("kj", "Kuanyama", "Latin"), ("naq", "Nama", "Latin"),
    ("umb", "Umbundu", "Latin"), ("kmb", "Kimbundu", "Latin"), ("vmw", "Makhuwa", "Latin"),
    ("sg", "Sango", "Latin"), ("ewo", "Ewondo", "Latin"), ("dua", "Duala", "Latin"),
    ("bas", "Basa", "Latin"), ("bum", "Bulu", "Latin"), ("mg", "Malagasy", "Latin"),
    ("mfe", "Morisyen", "Latin"), ("crs", "Seselwa Creole French", "Latin"), ("din", "Dinka", "Latin"),
    ("nus", "Nuer", "Latin"), ("kbl", "Kanembu", "Latin"), ("shu", "Chadian Arabic", "Arabic"),
    # Americas & Pacific
    ("qu", "Quechua", "Latin"), ("ay", "Aymara", "Latin"), ("gn", "Guarani", "Latin"),
    ("nah", "Nahuatl", "Latin"), ("yua", "Yucatec Maya", "Latin"), ("quc", "Kiche", "Latin"),
    ("mam", "Mam", "Latin"), ("kek", "Qeqchi", "Latin"), ("zap", "Zapotec", "Latin"),
    ("mix", "Mixtec", "Latin"), ("oto", "Otomi", "Latin"), ("arn", "Mapuche", "Latin"),
    ("ht", "Haitian Creole", "Latin"), ("pap", "Papiamento", "Latin"), ("jam", "Jamaican Patois", "Latin"),
    ("srn", "Sranan Tongo", "Latin"), ("gcr", "Guianese Creole", "Latin"), ("chr", "Cherokee", "Cherokee"),
    ("nv", "Navajo", "Latin"), ("oj", "Ojibwa", "Latin"), ("cr", "Cree", "Canadian_Aboriginal"),
    ("iu", "Inuktitut", "Canadian_Aboriginal"), ("kl", "Kalaallisut", "Latin"), ("ik", "Inupiaq", "Latin"),
    ("dak", "Dakota", "Latin"), ("lkt", "Lakota", "Latin"), ("cho", "Choctaw", "Latin"),
    ("mus", "Muscogee", "Latin"), ("moh", "Mohawk", "Latin"), ("haw", "Hawaiian", "Latin"),
    ("mi", "Maori", "Latin"), ("sm", "Samoan", "Latin"), ("to", "Tongan", "Latin"),
    ("fj", "Fijian", "Latin"), ("ty", "Tahitian", "Latin"), ("rar", "Rarotongan", "Latin"),
    ("niu", "Niuean", "Latin"), ("mh", "Marshallese", "Latin"), ("gil", "Gilbertese", "Latin"),
    ("tvl", "Tuvaluan", "Latin"), ("na", "Nauru", "Latin"), ("pau", "Palauan", "Latin"),
    ("chk", "Chuukese", "Latin"), ("pon", "Pohnpeian", "Latin"), ("kos", "Kosraean", "Latin"),
    ("yap", "Yapese", "Latin"), ("tpi", "Tok Pisin", "Latin"), ("bi", "Bislama", "Latin"),
    ("pis", "Pijin", "Latin"), ("ho", "Hiri Motu", "Latin"), ("wbp", "Warlpiri", "Latin"),
    ("pjt", "Pitjantjatjara", "Latin"), ("rop", "Kriol", "Latin"),
]


def main() -> None:
    spans = compute_script_spans()
    languages: dict[str, dict[str, object]] = {}
    for code, name, script in CATALOG:
        languages[code] = {
            "code": code,
            "name": name,
            "script": script,
            "rtl": script in RTL_SCRIPTS,
            "spaceless": script in SPACELESS_SCRIPTS,
        }
    payload = {
        "version": 1,
        "source": "CLDR/ISO-639 catalog + Python unicodedata dynamic script spans",
        "language_count": len(languages),
        "scripts": spans,
        "languages": languages,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(languages)} languages and {len(spans)} scripts to {OUT}")


if __name__ == "__main__":
    main()
