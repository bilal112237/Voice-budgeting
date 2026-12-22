import math


def levenshtein_distance(a: str, b: str) -> int:
    """Dynamic Programming edit distance for repairing ASR typos (pure Python)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)

    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i] + [0] * len(b)
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr[j] = min(
                prev[j] + 1,        # deletion
                curr[j - 1] + 1,    # insertion
                prev[j - 1] + cost, # substitution
            )
        prev = curr
    return prev[-1]


def fuzzy_match_category_keyword(
    token: str,
    single_word_keywords: list[tuple[str, str]],
    skip_words: set[str],
) -> tuple[str, str, int] | None:
    """
    Matches a misspelled ASR token to a single-word category keyword using
    Levenshtein DP distance.
    - Skips words shorter than 5 chars or common filler/number words to prevent false hits.
    - Allows edit distance <= 1 for 5-6 char words, <= 2 for 7+ char words.
    - Returns None on ties between different categories so the LLM handles ambiguity.
    """
    word = token.lower().strip()
    if len(word) < 5 or word in skip_words:
        return None

    limit = 1 if len(word) <= 6 else 2
    best_dist = limit + 1
    matches: list[tuple[str, str, int]] = []

    for category, kw in single_word_keywords:
        if abs(len(word) - len(kw)) > limit:
            continue
        dist = levenshtein_distance(word, kw)
        if dist <= limit:
            if dist < best_dist:
                best_dist = dist
                matches = [(category, kw, dist)]
            elif dist == best_dist:
                matches.append((category, kw, dist))

    if not matches:
        return None

    matched_cats = {m[0] for m in matches}
    if len(matched_cats) != 1:
        return None

    return matches[0]


def detect_amount_anomaly(
    amount: float | None,
    past_amounts: list[float] | None,
    z_threshold: float = 2.5,
) -> dict:
    """
    Flags unusually large/small transactions for the same category using Z-score.
    Requires at least 5 past amounts to avoid noisy alerts on new users.
    """
    if amount is None or not past_amounts or len(past_amounts) < 5:
        return {"is_anomaly": False, "z_score": None}

    mean = sum(past_amounts) / len(past_amounts)
    variance = sum((x - mean) ** 2 for x in past_amounts) / len(past_amounts)
    std = math.sqrt(variance)

    if std == 0:
        return {"is_anomaly": amount > mean * 3, "z_score": None}

    z = (amount - mean) / std
    return {"is_anomaly": abs(z) >= z_threshold, "z_score": round(z, 2)}


def hill_climb_threshold(
    probs: list[float],
    labels: list[bool],
    start: float = 0.50,
    step: float = 0.05,
    max_iters: int = 40,
    starts: list[float] | None = None,
) -> dict:
    """
    Multi-start (Random-Restart style) steepest-ascent Hill Climbing to find
    the confidence threshold that maximizes F1 while escaping flat plateaus.
    """
    def f1_at(thr: float) -> float:
        tp = sum(1 for p, y in zip(probs, labels) if (p < thr) and y)
        fp = sum(1 for p, y in zip(probs, labels) if (p < thr) and not y)
        fn = sum(1 for p, y in zip(probs, labels) if (p >= thr) and y)
        prec = tp / (tp + fp) if (tp + fp) else 0.0
        rec = tp / (tp + fn) if (tp + fn) else 0.0
        return (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0

    # Grid of spaced starting points avoids getting trapped on a single plateau
    restart_points = starts if starts is not None else [round(i * 0.10, 2) for i in range(1, 10)]
    best_thr, best_raw_f1 = round(start, 2), -1.0

    for s in restart_points:
        current = round(s, 2)
        current_score = f1_at(current)

        for _ in range(max_iters):
            neighbors = [
                round(t, 2)
                for t in (current - step, current + step)
                if 0.05 <= t <= 0.95
            ]
            best_n, best_s = current, current_score
            for n in neighbors:
                sc = f1_at(n)
                if sc > best_s:
                    best_n, best_s = n, sc
            if best_n == current:
                break
            current, current_score = best_n, best_s

        if current_score > best_raw_f1:
            best_thr, best_raw_f1 = current, current_score

    return {"best_threshold": best_thr, "best_f1": round(best_raw_f1, 4)}