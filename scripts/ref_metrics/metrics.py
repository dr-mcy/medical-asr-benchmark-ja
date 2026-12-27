# -*- coding: utf-8 -*-
"""声見え評価の指標（標準ライブラリのみ。本番 venv でも変換 venv でも動く）。

正規化:
  * CER: NFKC → 小文字化 → 空白・句読点（Unicode 区分 P*）除去。micro（総編集数/総正解文字数）と文単位の両方。
  * 用語・薬剤・数値・左右の判定: 上に加えて、漢数字（単位の直前のみ）→算用数字、mg→ミリグラム、
    みぎ/ひだり→右/左、パーセント→% を揃える。用語・薬剤は aliases.tsv の別表記も正解とみなす。
  * CER 自体には別表記の同一視を入れない（MRI と エムアールアイ は誤りとして数える）。
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from pathlib import Path

CORPUS_DIR = Path(__file__).resolve().parent / "corpus"

NUM_RE = re.compile(
    r"\d+(?:\.\d+)?(?:ミリグラム|ミリ|時間|週間|日間|か月|ヶ月|つ|回|日|月|年|歳|分|秒|錠|%|点|度)?|半錠"
)
NEG_RE = re.compile(r"ない|なかっ|なく|ません|なし|無し|無い|ずに")
LAT_RE = re.compile(r"左右|両|右|左")

_KANJI_DIGIT = {"〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_KANJI_UNIT_AFTER = r"(?=回|日|週|か月|ヶ月|ミリ|時間|分|秒|錠|歳|つ|年|月|度|点|%|パーセント|本|個|包)"
_KANJI_NUM = re.compile(r"([〇一二三四五六七八九十百]+)" + _KANJI_UNIT_AFTER)


def _kanji_to_int(s: str) -> int:
    if "十" not in s and "百" not in s:  # 一二 → 12 のように位取りで並べる
        return int("".join(str(_KANJI_DIGIT[c]) for c in s))
    total, cur = 0, 0
    for ch in s:
        if ch in _KANJI_DIGIT:
            cur = _KANJI_DIGIT[ch]
        elif ch == "十":
            total += (cur or 1) * 10
            cur = 0
        elif ch == "百":
            total += (cur or 1) * 100
            cur = 0
    return total + cur


def strip_punct(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return "".join(ch for ch in text if not ch.isspace() and not unicodedata.category(ch).startswith("P"))


def norm_cer(text: str) -> str:
    return strip_punct(text)


def norm_match(text: str) -> str:
    t = strip_punct(text)
    t = re.sub(r"(?<![a-z])mg(?![a-z])", "ミリグラム", t)
    t = re.sub(r"(?<![a-z])ml(?![a-z])", "ミリリットル", t)
    t = _KANJI_NUM.sub(lambda m: str(_kanji_to_int(m.group(1))), t)
    t = t.replace("パーセント", "%").replace("みぎ", "右").replace("ひだり", "左")
    return t


def edit_distance(a: str, b: str) -> int:
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer_pair(ref: str, hyp: str) -> tuple[int, int]:
    r, h = norm_cer(ref), norm_cer(hyp)
    return edit_distance(r, h), len(r)


# ---------------------------------------------------------------- 語彙
def load_lexicon() -> list[str]:
    path = CORPUS_DIR / "lexicon.txt"
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]


def load_aliases() -> dict[str, list[str]]:
    path = CORPUS_DIR / "aliases.tsv"
    out: dict[str, list[str]] = {}
    if path.is_file():
        for ln in path.read_text(encoding="utf-8").splitlines():
            if ln.strip() and not ln.startswith("#") and "\t" in ln:
                k, v = ln.split("\t", 1)
                out[k] = [x for x in v.split("|") if x]
    return out


def forms(word: str, aliases: dict[str, list[str]]) -> list[str]:
    return [norm_match(w) for w in [word, *aliases.get(word, [])]]


def has_word(hyp_norm: str, word: str, aliases) -> bool:
    return any(f in hyp_norm for f in forms(word, aliases))


def lexicon_counts(text_norm: str, lexicon: list[str], aliases) -> Counter:
    """最長一致で伏せ字にしながら語彙の出現回数を数える（CT が SPECT の一部に当たる等を避ける）。"""
    items = []
    for w in lexicon:
        for f in forms(w, aliases):
            items.append((f, w))
    items.sort(key=lambda x: -len(x[0]))
    t = text_norm
    c: Counter = Counter()
    for f, w in items:
        n = t.count(f)
        if n:
            c[w] += n
            t = t.replace(f, "□" * len(f))
    return c


def number_tokens(text_norm: str) -> list[str]:
    return NUM_RE.findall(text_norm)


def num_present(token: str, hyp_norm: str) -> bool:
    tail = r"(?!\d)" if token[-1].isdigit() else ""
    return re.search(r"(?<!\d)" + re.escape(token) + tail, hyp_norm) is not None


# ---------------------------------------------------------------- 採点
def score(rows: list[dict], hyps: dict[str, str]) -> dict:
    """rows: コーパス行。hyps: {id: 認識結果}。返り値は集計 + 文単位。"""
    aliases = load_aliases()
    lex = load_lexicon()
    tot_edit = tot_ref = 0
    per = {}
    term_total = term_miss = drug_total = drug_miss = 0
    ins_total: Counter = Counter()
    ids = {k: [] for k in ("term_miss", "drug_error", "num_miss", "num_extra", "neg_lost", "neg_added", "lat_error",
                           "ins")}
    neg_lost_n = neg_added_n = num_miss_n = num_extra_n = 0
    lat_kinds: Counter = Counter()
    for r in rows:
        rid = r["id"]
        hyp = hyps.get(rid, "")
        e, n = cer_pair(r["text"], hyp)
        tot_edit += e
        tot_ref += n
        rn, hn = norm_match(r["text"]), norm_match(hyp)
        entry = {"hyp": hyp, "edits": e, "ref_len": n, "cer": round(e / n, 4) if n else 0.0}

        miss_terms = [t for t in r["terms"] if not has_word(hn, t, aliases)]
        term_total += len(r["terms"])
        term_miss += len(miss_terms)
        if miss_terms:
            ids["term_miss"].append(rid)
        miss_drugs = [d for d in r["drugs"] if not has_word(hn, d, aliases)]
        drug_total += len(r["drugs"])
        drug_miss += len(miss_drugs)
        if miss_drugs:
            ids["drug_error"].append(rid)
        entry["missed_terms"], entry["missed_drugs"] = miss_terms, miss_drugs

        # 誤挿入（lexicon 中で hyp にあり ref に無い）
        cr, ch = lexicon_counts(rn, lex, aliases), lexicon_counts(hn, lex, aliases)
        inserted = {w: ch[w] - cr.get(w, 0) for w in ch if ch[w] > cr.get(w, 0)}
        if inserted:
            ids["ins"].append(rid)
            ins_total.update(inserted)
        entry["inserted_terms"] = inserted

        # 数値
        miss_nums = [t for t in (norm_match(x) for x in r["numbers"]) if not num_present(t, hn)]
        ref_nc, hyp_nc = Counter(number_tokens(rn)), Counter(number_tokens(hn))
        extra_nums = sorted((hyp_nc - ref_nc).elements())
        num_miss_n += len(miss_nums)
        num_extra_n += len(extra_nums)
        if miss_nums:
            ids["num_miss"].append(rid)
        if extra_nums:
            ids["num_extra"].append(rid)
        entry["missed_numbers"], entry["extra_numbers"] = miss_nums, extra_nums

        # 否定（形式の数で比較）
        nr, nh = len(NEG_RE.findall(rn)), len(NEG_RE.findall(hn))
        if nr > nh:
            neg_lost_n += nr - nh
            ids["neg_lost"].append(rid)
        elif nh > nr:
            neg_added_n += nh - nr
            ids["neg_added"].append(rid)
        entry["neg"] = [nr, nh]

        # 左右（出現順の列で比較）
        lr, lh = LAT_RE.findall(rn), LAT_RE.findall(hn)
        if lr != lh:
            ids["lat_error"].append(rid)
            if len(lr) == len(lh) and all(a == b or {a, b} == {"右", "左"} for a, b in zip(lr, lh)):
                kind = "swap"            # 右↔左の取り違え
            elif len(lh) < len(lr):
                kind = "missing"         # 左右の語が落ちた
            else:
                kind = "extra_or_changed"  # 余分な左右語、または両/左右 への変化
            lat_kinds[kind] += 1
            entry["lat"] = [lr, lh, kind]
        per[rid] = entry

    def rate(a, b):
        return round(a / b, 4) if b else None

    n_ins = sum(ins_total.values())
    return {
        "n_sentences": len(rows),
        "cer_micro": rate(tot_edit, tot_ref), "edits": tot_edit, "ref_chars": tot_ref,
        "cer_sentence_mean": round(sum(p["cer"] for p in per.values()) / max(len(per), 1), 4),
        "term_total": term_total, "term_miss": term_miss, "term_miss_rate": rate(term_miss, term_total),
        "drug_total": drug_total, "drug_error": drug_miss, "drug_error_rate": rate(drug_miss, drug_total),
        "med_miss_rate": rate(term_miss + drug_miss, term_total + drug_total),
        "inserted_terms_total": n_ins, "inserted_terms": dict(ins_total),
        "num_total": sum(len(r["numbers"]) for r in rows), "num_miss": num_miss_n, "num_extra": num_extra_n,
        "neg_total": sum(len(NEG_RE.findall(norm_match(r["text"]))) for r in rows),
        "neg_lost": neg_lost_n, "neg_added": neg_added_n,
        "lat_total": sum(len(LAT_RE.findall(norm_match(r["text"]))) for r in rows),
        "lat_error_sentences": len(ids["lat_error"]), "lat_kinds": dict(lat_kinds),
        "ids": ids, "sentences": per,
    }


def critical_error_sentences(m: dict) -> list[str]:
    """薬剤・数値・否定・左右のいずれかが誤った文の id（重複なし）。"""
    s = set()
    for k in ("drug_error", "num_miss", "num_extra", "neg_lost", "neg_added", "lat_error"):
        s.update(m["ids"][k])
    return sorted(s)
