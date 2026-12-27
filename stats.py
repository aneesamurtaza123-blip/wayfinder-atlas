"""
stats.py - country comparison: mean, median and Mann-Whitney U test per measure.
"""
import math

import pandas as pd
from scipy.stats import mannwhitneyu, norm

NUMERIC_MEASURES = {
    "M1_menu_depth": "M1 Menu depth (clicks)",
    "M2_menu_items": "M2 Menu items",
    "M5_headlines_first_screen": "M5 Headlines on first screen",
    "M5b_total_links": "M5b Total links",
    "M6_page_length_screens": "M6 Page length (screens)",
    "M7_trust_cues": "M7 Trust cues (0-4)",
    "M7_footer_trust_links": "M7b Imprint/contact links (0-2)",
}
BINARY_MEASURES = {
    "M2b_menu_hidden": "M2b Hidden menu",
    "M3b_search_visible": "M3b Visible search field",
    "M4_breadcrumbs": "M4 Breadcrumbs",
}


def note(p):
    if p is None:
        return "not enough data"
    if p < 0.05:
        return "significant difference"
    if p < 0.10:
        return "tendency, not significant"
    return "no clear difference"


def compare(df: pd.DataFrame) -> dict:
    df = df[df["status"] == "ok"].copy()
    countries = sorted(df["country"].dropna().unique().tolist())
    out = {"countries": countries, "numeric": [], "binary": []}
    two = len(countries) == 2
    for col, label in NUMERIC_MEASURES.items():
        if col not in df:
            continue
        entry = {"measure": col, "label": label, "groups": {}}
        vals = {}
        for c in countries:
            v = pd.to_numeric(df.loc[df["country"] == c, col], errors="coerce").dropna()
            vals[c] = v
            entry["groups"][c] = {
                "n": int(len(v)),
                "mean": round(float(v.mean()), 2) if len(v) else None,
                "median": round(float(v.median()), 2) if len(v) else None,
                "values": [float(x) for x in v],
            }
        entry["U"] = entry["p"] = entry["r"] = None
        if two and all(len(vals[c]) >= 2 for c in countries):
            a, b = vals[countries[0]], vals[countries[1]]
            if a.nunique() + b.nunique() > 1 and not (set(a) == set(b) and a.nunique() == 1):
                res = mannwhitneyu(a, b, alternative="two-sided", use_continuity=False)
                z = norm.isf(res.pvalue / 2)
                entry["U"] = round(float(res.statistic), 1)
                entry["p"] = round(float(res.pvalue), 3)
                entry["r"] = round(float(z / math.sqrt(len(a) + len(b))), 2)
        entry["note"] = note(entry["p"])
        if entry["p"] is None and two and all(len(vals[c]) >= 2 for c in countries):
            entry["note"] = "no difference (all values equal)"
        out["numeric"].append(entry)
    for col, label in BINARY_MEASURES.items():
        if col not in df:
            continue
        entry = {"measure": col, "label": label, "groups": {}}
        for c in countries:
            v = df.loc[df["country"] == c, col].dropna().astype(bool)
            entry["groups"][c] = {"yes": int(v.sum()), "n": int(len(v))}
        out["binary"].append(entry)
    return out


# ---------------------------------------------------------------- AI comparison
AI_MEASURES = {
    "M2_menu_items": ("M2 Menu items", "num", 1),
    "M2b_menu_hidden": ("M2b Hidden menu", "bin", 0),
    "M3_search_position": ("M3 Search position", "cat", 0),
    "M3b_search_visible": ("M3b Visible search field", "bin", 0),
    "M5_headlines_first_screen": ("M5 Headlines on first screen", "num", 2),
    "M6_page_length_screens": ("M6 Page length (screens)", "num", 0.5),
    "M7_footer_trust_links": ("M7 Imprint/contact links (0-2)", "num", 0),
}


def _same(a, b, kind, tol):
    if kind == "num":
        return abs(float(a) - float(b)) <= tol
    if kind == "bin":
        return bool(a) == bool(b)
    return str(a).lower() == str(b).lower()


def _kappa(pairs):
    """Cohen's kappa for categorical pairs (None if not computable)."""
    if len(pairs) < 2:
        return None
    cats = sorted({str(x) for p in pairs for x in p})
    n = len(pairs)
    po = sum(str(a) == str(b) for a, b in pairs) / n
    pe = sum((sum(str(a) == c for a, _ in pairs) / n) * (sum(str(b) == c for _, b in pairs) / n) for c in cats)
    return None if pe >= 1 else round((po - pe) / (1 - pe), 2)


def compare_llm(rows: list, models: list, labels: dict) -> dict:
    ok = [r for r in rows if r.get("status") == "ok" and isinstance(r.get("ai"), dict)]
    out = {"models": models, "labels": labels, "measures": [], "overall": {}, "countries": {}, "sites": []}
    totals = {m: [0, 0] for m in models}
    for col, (label, kind, tol) in AI_MEASURES.items():
        entry = {"measure": col, "label": label, "tolerance": tol if kind == "num" else None, "models": {}}
        for m in models:
            pairs = [(r.get(col), r["ai"][m].get(col)) for r in ok
                     if m in r["ai"] and "error" not in r["ai"][m]
                     and r.get(col) is not None and r["ai"][m].get(col) is not None]
            agree = sum(_same(a, b, kind, tol) for a, b in pairs)
            e = {"n": len(pairs), "agree": agree,
                 "pct": round(100 * agree / len(pairs)) if pairs else None}
            if kind == "num" and pairs:
                e["mad"] = round(sum(abs(float(a) - float(b)) for a, b in pairs) / len(pairs), 2)
            else:
                e["kappa"] = _kappa([(str(a), str(b)) for a, b in pairs]) if pairs else None
            entry["models"][m] = e
            totals[m][0] += agree
            totals[m][1] += len(pairs)
        # do all AIs agree with each other?
        trip = [r for r in ok if all(m in r["ai"] and r["ai"][m].get(col) is not None for m in models)]
        if len(models) > 1 and trip:
            same = sum(all(_same(r["ai"][models[0]][col], r["ai"][m][col], kind, tol) for m in models[1:]) for r in trip)
            entry["ai_vs_ai_pct"] = round(100 * same / len(trip))
        out["measures"].append(entry)
    out["overall"] = {m: (round(100 * a / n) if n else None) for m, (a, n) in totals.items()}
    # country comparison seen through each source
    base = pd.DataFrame(ok)
    if len(base):
        src = {"measured": base}
        for m in models:
            d = base.copy()
            for col in AI_MEASURES:
                d[col] = [r["ai"].get(m, {}).get(col) if "error" not in r["ai"].get(m, {}) else None for r in ok]
            src[m] = d
        for name, d in src.items():
            res = compare(d)
            out["countries"][name] = [{"measure": e["measure"], "label": e["label"], "p": e["p"], "r": e["r"],
                                       "medians": {c: g["median"] for c, g in e["groups"].items()}}
                                      for e in res["numeric"] if e["measure"] in AI_MEASURES]
    for r in ok:
        out["sites"].append({"code": r["code"], "country": r["country"],
                             "measured": {c: r.get(c) for c in AI_MEASURES},
                             "ai": {m: r["ai"].get(m, {}) for m in models}})
    return out
