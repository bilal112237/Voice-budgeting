import json
import logging
import re
from groq import Groq
from config import Config

try:
    from services.ai_algorithms import (
        detect_amount_anomaly,
        fuzzy_match_category_keyword,
    )
except ImportError:
    from ai_algorithms import (
        detect_amount_anomaly,
        fuzzy_match_category_keyword,
    )

logger = logging.getLogger(__name__)

URDU_DIGIT_TABLE = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)

# Longest phrases first so "dhai hazar" is replaced before "hazar"
URDU_MODIFIERS = {
    "paune": -0.25, "pone": -0.25, "پونے": -0.25,
    "sawa": 0.25, "sawh": 0.25, "سوا": 0.25, "سوہ": 0.25, "سوه": 0.25, "سوھ": 0.25,
    "saarhay": 0.5, "sarhay": 0.5, "saadhay": 0.5, "sadhay": 0.5, "ساڑھے": 0.5,
}

URDU_SPECIAL = {
    "dedh": 1.5, "dairh": 1.5, "ڈیڑھ": 1.5,
    "dhai": 2.5, "dhaai": 2.5, "ڈھائی": 2.5,
}

URDU_BASE_NUMBERS = {
    "ek": 1, "aik": 1, "ایک": 1,
    "do": 2, "دو": 2,
    "teen": 3, "تین": 3,
    "char": 4, "chaar": 4, "چار": 4,
    "panch": 5, "paanch": 5, "پانچ": 5,
    "che": 6, "chay": 6, "چھ": 6,
    "saat": 7, "سات": 7,
    "aath": 8, "آٹھ": 8,
    "nau": 9, "نو": 9,
    "das": 10, "dus": 10, "دس": 10,
    "gyarah": 11, "گیارہ": 11,
    "barah": 12, "بارہ": 12,
    "pandrah": 15, "پندرہ": 15,
    "bees": 20, "بیس": 20,
    "pachees": 25, "پچیس": 25,
    "tees": 30, "تیس": 30,
    "chalees": 40, "چالیس": 40,
    "pachas": 50, "پچاس": 50,
}

URDU_UNITS = {
    "sau": 100, "so": 100, "سو": 100,
    "hazar": 1000, "hazaar": 1000, "ہزار": 1000,
    "lakh": 100000, "lac": 100000, "لاکھ": 100000,
    "crore": 10000000, "karor": 10000000, "کروڑ": 10000000,
}


def _regex_group(words) -> str:
    return "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))


_MOD_PAT = _regex_group(URDU_MODIFIERS)
_SPEC_PAT = _regex_group(URDU_SPECIAL)
_BASE_PAT = _regex_group(URDU_BASE_NUMBERS) + r"|\d+(?:\.\d+)?"
_UNIT_PAT = _regex_group(URDU_UNITS)

URDU_NUMBER_REGEX = re.compile(
    rf"(?<!\w)(?:"
    rf"(?P<spec>{_SPEC_PAT})\s+(?P<spec_unit>{_UNIT_PAT})"
    rf"|(?P<mod>{_MOD_PAT})(?:\s+(?P<mod_base>{_BASE_PAT}))?\s+(?P<mod_unit>{_UNIT_PAT})"
    rf"|(?P<base>{_BASE_PAT})\s+(?P<unit>{_UNIT_PAT})"
    rf")(?!\w)"
)


def _expand_urdu_numbers(text: str) -> str:
    """Applies simple (base + modifier) * unit formula to Urdu/Roman Urdu numbers."""
    def _replace(m: re.Match) -> str:
        if m.group("spec"):
            val = URDU_SPECIAL[m.group("spec")] * URDU_UNITS[m.group("spec_unit")]
            return f" {int(val) if val.is_integer() else val} "

        if m.group("mod"):
            offset = URDU_MODIFIERS[m.group("mod")]
            base_tok = m.group("mod_base")
            base = 1.0 if base_tok is None else float(URDU_BASE_NUMBERS.get(base_tok, base_tok))
            val = (base + offset) * URDU_UNITS[m.group("mod_unit")]
            return f" {int(val) if val.is_integer() else val} "

        base_tok = m.group("base")
        unit_tok = m.group("unit")
        # Prevent English sentences like "I paid 500 so I left" from multiplying by 100
        if unit_tok == "so" and re.fullmatch(r"\d+(?:\.\d+)?", base_tok):
            return m.group(0)
        base = float(URDU_BASE_NUMBERS.get(base_tok, base_tok))
        val = base * URDU_UNITS[unit_tok]
        return f" {int(val) if val.is_integer() else val} "

    return URDU_NUMBER_REGEX.sub(_replace, text)

# Unambiguous keywords for fast-path local classification (zero LLM call)
CATEGORY_KEYWORDS = {
    "Food & Drinks": {
        "en": ["biryani", "chai", "tea", "coffee", "samosa", "paratha", "nashta", "breakfast", "lunch", "dinner", "burger", "pizza", "shawarma", "restaurant", "cafe", "canteen", "cold drink", "juice"],
        "ur": ["بریانی", "چائے", "سموسے", "سموسہ", "پراٹھا", "ناشتہ", "کھانا", "کھانے", "برگر", "پیزا"],
    },
    "Transport & Fuel": {
        "en": ["petrol", "fuel", "diesel", "uber", "indrive", "careem", "yango", "rickshaw", "rikshaw", "kiraya", "bus fare", "toll tax", "oil change"],
        "ur": ["پیٹرول", "پٹرول", "رکشہ", "رکشے", "کرایہ", "اوبر"],
    },
    "Bills & Utilities": {
        "en": ["bijli", "electricity", "wapda", "lesco", "mepco", "gas bill", "sui gas", "ptcl", "internet bill", "wifi bill", "broadband", "water bill", "mobile load", "easy load"],
        "ur": ["بجلی", "گیس کا بل", "انٹرنیٹ کا", "پانی کا بل"],
    },
    "Groceries": {
        "en": ["grocery", "groceries", "sabzi", "vegetables", "fruits", "ration", "doodh", "dahi", "aata", "atta", "chawal", "daal", "chini", "cooking oil", "double roti", "anday"],
        "ur": ["سبزی", "پھل", "آٹا", "چاول", "دودھ", "دہی", "چینی", "راشن"],
    },
    "Shopping": {
        "en": ["daraz", "laptop","shoes", "jootay", "shirt", "jacket", "sweater", "kapray", "kapde", "perfume", "headphones", "mobile cover"],
        "ur": ["دراز", "جوتے", "کپڑے", "شاپنگ"],
    },
    "Health": {
        "en": ["doctor", "pharmacy", "medicine", "medicines", "dawai", "dawaiyan", "medical store", "hospital", "clinic", "blood test", "dentist", "dental"],
        "ur": ["ڈاکٹر", "دوائی", "دوائیاں", "میڈیکل", "ہسپتال", "کلینک"],
    },
    "Education": {
        "en": ["semester fee", "tuition fee", "college fee", "university fee", "school fee", "textbook", "photocopy", "assignment", "stationery", "exam fee"],
        "ur": ["فیس", "کتابیں", "یونیورسٹی", "کالج"],
    },
    "Entertainment": {
        "en": ["netflix", "spotify", "cinema", "movie ticket", "bowling", "gaming zone", "concert", "cricket ticket"],
        "ur": ["سنیما", "فلم", "ٹکٹ"],
    },
    "Salary": {
        "en": ["salary", "tankhwah", "paycheck", "stipend", "payroll"],
        "ur": ["تنخواہ"],
    },
    "Freelance": {
        "en": ["freelance", "upwork", "fiverr", "client payment", "client paid"],
        "ur": ["فری لانس"],
    },
    "Allowance": {
        "en": ["pocket money", "eidi", "allowance", "jaib kharch"],
        "ur": ["جیب خرچ", "عیدی"],
    },
    "Business": {
        "en": ["dukan", "shop sales", "bikri", "kamai", "wholesale", "inventory"],
        "ur": ["دکان", "فروخت", "بکری"],
    },
}

# Words that signal ambiguity, multiple values, or reversal -> always send to LLM
BAILOUT_WORDS = {
    "shayad", "maybe", "approx", "around", "ya", "or", "not", "nahi",
    "cancel", "refund", "wapis", "return", "udhaar", "udhar", "borrow",
    "شاید", "نہیں", "واپس", "ادھار",
}

INCOME_CUE_WORDS = {
    "received", "earned", "credited", "milay", "mila", "aaye", "aayi", "bheje", "bheja",
    "ملا", "ملے", "آگئی",
}

EXPENSE_CUE_WORDS = {
    "spent", "paid", "bought", "kharch", "diye", "diya", "dalwaya", "khareeda", "khareedi",
    "خرچ", "دیا", "دیے", "خریدا", "ڈلوایا",
}

# Precomputed index for fast Levenshtein DP typo repair (single English/Roman Urdu words >= 5 chars)
SINGLE_WORD_EN_KEYWORDS = [
    (cat, kw)
    for cat, groups in CATEGORY_KEYWORDS.items()
    for kw in groups["en"]
    if " " not in kw and len(kw) >= 5
]

# Common words that should never be fuzzy-corrected into a category keyword
FUZZY_SKIP_WORDS = (
    BAILOUT_WORDS
    | INCOME_CUE_WORDS
    | EXPENSE_CUE_WORDS
    | set(URDU_MODIFIERS)
    | set(URDU_SPECIAL)
    | set(URDU_BASE_NUMBERS)
    | set(URDU_UNITS)
    | {
        "short", "start", "smart", "water", "party", "money", "rupay", "rupees",
        "today", "yesterday", "month", "weekly", "daily", "friend", "doston",
        "office", "market", "bazar", "online", "transfer", "payment", "client",
        "project", "order", "ordered", "delivery", "their", "there", "where",
        "about", "after", "later", "total", "extra", "other", "kharcha",
    }
)


def _get_groq_client() -> Groq:
    api_key = Config.GROQ_API_KEY
    if not api_key or api_key.startswith("gsk_your_"):
        raise ValueError("GROQ_API_KEY is missing or still set to the placeholder value in backend/.env")
    return Groq(api_key=api_key)


def _has_word(text_lower: str, phrase: str, is_urdu: bool = False) -> bool:
    if is_urdu:
        return phrase in text_lower
    return re.search(rf"\b{re.escape(phrase)}\b", text_lower) is not None


def _extract_amount_code(text: str) -> float | None:
    """Pure Python extractor for digits, 'k' shorthand, and common Urdu number phrases."""
    working = text.translate(URDU_DIGIT_TABLE).lower()

    # Expand shorthand like "1.5k" or "5k" -> "1500" or "5000"
    def _expand_k(match: re.Match) -> str:
        val = float(match.group(1)) * 1000
        return str(int(val)) if val.is_integer() else str(val)

    working = re.sub(r"\b(\d+(?:\.\d+)?)\s*k\b", _expand_k, working)

    # Expand known spoken Pakistani number phrases
    working = _expand_urdu_numbers(working)

    # Strip commas inside numbers (e.g. 1,500 -> 1500)
    working = re.sub(r"(?<=\d),(?=\d{3}\b)", "", working)

    matches = re.findall(r"(?<!\d)\d+(?:\.\d+)?(?!\d)", working)
    if len(matches) != 1:
        return None

    try:
        value = round(float(matches[0]), 2)
        return value if value > 0 else None
    except ValueError:
        return None


def _try_rule_based_parse(transcript: str) -> dict | None:
    """
    Fast path: resolves clear, unambiguous transactions in pure Python (<1 ms, 0 LLM tokens).
    Tier 1A: exact keyword match.
    Tier 1B: Levenshtein DP fuzzy repair if exact match finds 0 categories.
    Returns None whenever anything is ambiguous so the LLM takes over.
    """
    text_norm = transcript.translate(URDU_DIGIT_TABLE).strip()
    text_lower = text_norm.lower()

    # Bail out to LLM on uncertainty, refunds, or negations
    for word in BAILOUT_WORDS:
        is_urdu = any("\u0600" <= ch <= "\u06FF" for ch in word)
        if _has_word(text_lower, word, is_urdu=is_urdu):
            return None

    amount = _extract_amount_code(text_norm)
    if amount is None:
        return None

    # Tier 1A: Exact keyword matching
    matched_categories = []
    for category, kw_groups in CATEGORY_KEYWORDS.items():
        en_hit = any(_has_word(text_lower, kw, is_urdu=False) for kw in kw_groups["en"])
        ur_hit = any(_has_word(text_lower, kw, is_urdu=True) for kw in kw_groups["ur"])
        if en_hit or ur_hit:
            matched_categories.append(category)

    used_fuzzy = False

    # Tier 1B: Levenshtein DP phonetic typo repair (only if exact match found nothing)
    if not matched_categories:
        fuzzy_cats = set()
        repaired_notes = []
        for token in re.findall(r"[a-z]+", text_lower):
            hit = fuzzy_match_category_keyword(token, SINGLE_WORD_EN_KEYWORDS, FUZZY_SKIP_WORDS)
            if hit:
                cat, kw, dist = hit
                fuzzy_cats.add(cat)
                repaired_notes.append(f"{token}->{kw}(d={dist})")
        if len(fuzzy_cats) == 1:
            matched_categories = list(fuzzy_cats)
            used_fuzzy = True
            logger.info("NLU fast-path (Levenshtein DP) repaired %s", ", ".join(repaired_notes))

    # Only trust fast-path when exactly one category matches
    if len(matched_categories) != 1:
        return None

    category = matched_categories[0]
    income_set = set(Config.INCOME_CATEGORIES)
    tx_type = "income" if category in income_set else "expense"

    # Bail out if verb direction conflicts with category direction
    if tx_type == "expense":
        if any(_has_word(text_lower, w, is_urdu=any("\u0600" <= c <= "\u06FF" for c in w)) for w in INCOME_CUE_WORDS):
            return None
    else:
        if any(_has_word(text_lower, w, is_urdu=any("\u0600" <= c <= "\u06FF" for c in w)) for w in EXPENSE_CUE_WORDS):
            return None

    description = re.sub(r"\s+", " ", text_norm).strip()[:60]
    confidence = 0.86 if used_fuzzy else 0.92

    logger.info(
        "NLU fast-path (%s) matched category=%s amount=%s",
        "fuzzy-dp" if used_fuzzy else "rules",
        category,
        amount,
    )
    return {
        "transcript": text_norm,
        "type": tx_type,
        "amount": amount,
        "category": category,
        "description": description,
        "confidence": confidence,
        "needs_review": False,
    }


def _build_system_prompt() -> str:
    expense_cats = ", ".join(Config.EXPENSE_CATEGORIES)
    income_cats = ", ".join(Config.INCOME_CATEGORIES)

    return f"""You are a financial transaction parser for a Pakistani user speaking English, Urdu, or mixed Roman Urdu.
The input comes from speech-to-text, so fix obvious phonetic errors (for example "patrol" -> "petrol", "so"/"sow" -> "sau" = 100).

Return ONLY a valid JSON object with these exact keys:
- "amount_expression": short note showing how you converted the number, or null if none
- "type": strictly "expense" or "income"
- "amount": positive number in PKR (float or int), or null if no clear amount is stated
- "category": MUST match one of the allowed categories below exactly
- "description": short, clean 2 to 6 word summary of the transaction
- "confidence": float between 0.0 and 1.0

Allowed expense categories: [{expense_cats}]
Allowed income categories: [{income_cats}]

Pakistani number reference:
- dedh sau = 150, dhai sau = 250, panch sau / panch so = 500
- sawa hazar = 1250, dedh hazar = 1500, paune do hazar = 1750, dhai hazar = 2500
- saarhay teen hazar = 3500, panch hazar = 5000, ek lakh = 100000, 1.5k = 1500

Rules:
1. Spending words ("kharch", "diye", "dalwaya", "liya", "spent", "paid", "bought") -> "expense".
2. Receiving words ("milay", "aaye", "received", "earned", "salary", "pocket money", "bikri") -> "income".
3. If the amount is missing, uncertain ("500 ya 600"), or the text is not a financial transaction, set "amount" to null and "confidence" below 0.5.
4. Ensure "category" always matches "type" (never pair an income category with expense).

Examples:
Input: "Dhai hazar ka bijli ka bill diya"
Output: {{"amount_expression": "dhai hazar = 2500", "type": "expense", "amount": 2500, "category": "Bills & Utilities", "description": "Electricity bill payment", "confidence": 0.96}}

Input: "Client ne freelance project ke 25k bhej diye"
Output: {{"amount_expression": "25k = 25000", "type": "income", "amount": 25000, "category": "Freelance", "description": "Freelance project payment", "confidence": 0.97}}

Input: "Uhh shayad 500 ya 600 ka kuch liya tha"
Output: {{"amount_expression": "uncertain 500 or 600", "type": "expense", "amount": null, "category": "Other Expense", "description": "Uncertain purchase", "confidence": 0.25}}

Input: "Kal university ki chutti hai"
Output: {{"amount_expression": null, "type": "expense", "amount": null, "category": "Other Expense", "description": "Non-financial message", "confidence": 0.1}}
"""


def _parse_amount_value(raw_amount) -> float | None:
    if raw_amount is None:
        return None
    if isinstance(raw_amount, (int, float)):
        val = round(float(raw_amount), 2)
        return val if val > 0 else None
    cleaned = str(raw_amount).translate(URDU_DIGIT_TABLE)
    cleaned = re.sub(r"(rs\.?|pkr|/-|,|\s)", "", cleaned, flags=re.IGNORECASE)
    try:
        val = round(float(cleaned), 2)
        return val if val > 0 else None
    except ValueError:
        return None


def _normalize_result(raw: dict, transcript: str) -> dict:
    # Build case-insensitive category lookup so category and type always stay consistent
    expense_lookup = {c.lower(): c for c in Config.EXPENSE_CATEGORIES}
    income_lookup = {c.lower(): c for c in Config.INCOME_CATEGORIES}

    raw_type = str(raw.get("type", "expense")).strip().lower()
    tx_type = raw_type if raw_type in Config.VALID_TYPES else "expense"

    raw_cat_key = str(raw.get("category", "")).strip().lower()
    if raw_cat_key in income_lookup:
        category = income_lookup[raw_cat_key]
        tx_type = "income"
    elif raw_cat_key in expense_lookup:
        category = expense_lookup[raw_cat_key]
        tx_type = "expense"
    else:
        category = "Other Income" if tx_type == "income" else "Other Expense"

    try:
        confidence = round(max(0.0, min(1.0, float(raw.get("confidence", 0.0)))), 2)
    except (TypeError, ValueError):
        confidence = 0.0

    amount = _parse_amount_value(raw.get("amount"))
    # Pure-code backup only if the LLM thought it was clear but missed the number format
    if amount is None and confidence >= Config.CONFIDENCE_THRESHOLD:
        amount = _extract_amount_code(transcript)

    description = str(raw.get("description", "")).strip() or transcript[:60]
    needs_review = (amount is None) or (confidence < Config.CONFIDENCE_THRESHOLD)

    return {
        "transcript": transcript,
        "type": tx_type,
        "amount": amount,
        "category": category,
        "description": description,
        "confidence": confidence,
        "needs_review": needs_review,
    }


def _apply_anomaly_guard(result: dict, past_amounts: list[float] | None) -> dict:
    """Flags statistical outliers (e.g., ASR hearing 50000 instead of 500) for user review."""
    if not past_amounts:
        return result
    check = detect_amount_anomaly(result.get("amount"), past_amounts)
    if check["is_anomaly"]:
        logger.info(
            "Z-score anomaly flagged amount=%s category=%s z=%s",
            result.get("amount"),
            result.get("category"),
            check["z_score"],
        )
        result["needs_review"] = True
    return result


def extract_transaction(transcript: str, past_amounts: list[float] | None = None) -> dict:
    """
    Stage 2 (NLU): Uses fast local rules + Levenshtein DP typo repair first,
    falling back to Groq LLM when needed, followed by optional Z-score anomaly detection.
    """
    if not transcript or not transcript.strip():
        raise ValueError("Transcript cannot be empty.")

    cleaned_transcript = transcript.strip().translate(URDU_DIGIT_TABLE)

    # 1. Try zero-cost deterministic fast path (exact rules + Levenshtein DP repair)
    rule_result = _try_rule_based_parse(cleaned_transcript)
    if rule_result is not None:
        return _apply_anomaly_guard(rule_result, past_amounts)

    # 2. Fall back to Groq LLM for complex, ambiguous, or unseen phrasing
    logger.info("NLU falling back to Groq LLM for transcript: %s", cleaned_transcript[:60])
    client = _get_groq_client()

    llm_input = _expand_urdu_numbers(cleaned_transcript.lower()).strip()

    completion = client.chat.completions.create(
        model=Config.NLU_MODEL,
        temperature=0.0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": _build_system_prompt()},
            {"role": "user", "content": llm_input},
        ],
    )

    content = completion.choices[0].message.content or "{}"
    parsed = json.loads(content)
    normalized = _normalize_result(parsed, cleaned_transcript)
    return _apply_anomaly_guard(normalized, past_amounts)