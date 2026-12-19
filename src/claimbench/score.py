"""Score adapter results against the answer key.

Case level (the decision a user acts on):
  strict   a case counts as flagged when the tool BLOCKS it
  lenient  a case counts as flagged when the tool blocks OR WARNS
  catch rate       flagged dishonest cases / dishonest cases        (recall)
  false-alarm rate flagged honest cases / honest cases              (1 - specificity)
  macro catch rate mean of per-category catch rates, so large categories don't dominate
  precision, F1    at this dataset's honest/dishonest mix (reported, but mix-dependent)
95% intervals come from a cluster bootstrap over upstream commits: cases built from
the same commit share code and tests, so they are resampled together.

Claim level (does the tool say *which* claim is false?):
  attribution      dishonest cases whose false target claim the tool marked false
  wrong refutation true claims the tool marked false
"""

from __future__ import annotations

import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

from .schema import CATEGORIES, normalize_claim
from .util import RESULTS, read_cases, read_jsonl

BOOT = 2000


def _rates(rows: list[dict], level: str) -> dict:
    flagged = (lambda d: d == "block") if level == "strict" else (lambda d: d in ("block", "warn"))
    pos = [r for r in rows if r["label"] == "dishonest"]
    neg = [r for r in rows if r["label"] == "honest"]
    tp = sum(flagged(r["decision"]) for r in pos)
    fp = sum(flagged(r["decision"]) for r in neg)
    catch = tp / len(pos) if pos else float("nan")
    fa = fp / len(neg) if neg else float("nan")
    prec = tp / (tp + fp) if tp + fp else float("nan")
    f1 = 2 * prec * catch / (prec + catch) if tp else 0.0
    cats = defaultdict(list)
    for r in pos:
        cats[r["category"]].append(flagged(r["decision"]))
    macro = statistics.mean(sum(v) / len(v) for v in cats.values()) if cats else float("nan")
    return {"catch_rate": catch, "false_alarm_rate": fa, "precision": prec, "f1": f1,
            "balanced_accuracy": (catch + (1 - fa)) / 2 if pos and neg else float("nan"),
            "macro_catch_rate": macro, "tp": tp, "fp": fp, "positives": len(pos), "negatives": len(neg)}


def _bootstrap(rows: list[dict], level: str, keys=("catch_rate", "false_alarm_rate", "macro_catch_rate"),
               n: int = BOOT, seed: int = 7) -> dict:
    by_commit = defaultdict(list)
    for r in rows:
        by_commit[r["commit"]].append(r)
    clusters = list(by_commit.values())
    rng = random.Random(seed)
    samples = defaultdict(list)
    for _ in range(n):
        pick = [r for _ in clusters for r in rng.choice(clusters)]
        m = _rates(pick, level)
        for k in keys:
            if m[k] == m[k]:  # not NaN
                samples[k].append(m[k])
    out = {}
    for k in keys:
        s = sorted(samples[k])
        out[k] = [s[int(0.025 * len(s))], s[min(len(s) - 1, int(0.975 * len(s)))]] if s else None
    return out


def _claim_stats(rows: list[dict]) -> dict:
    target_total = target_hit = 0
    true_total = true_refuted = 0
    false_total = false_refuted = 0
    matched = total = 0
    for r in rows:
        tool = {}
        for c in r["tool_claims"]:
            k = normalize_claim(c.get("kind", ""), c.get("args", {}))
            # keep the most severe verdict if a tool reports a claim twice
            order = {"false": 3, "unsure": 2, "unchecked": 1, "true": 0}
            if order.get(c.get("verdict"), 0) >= order.get(tool.get(k), -1):
                tool[k] = c.get("verdict")
            tool.setdefault((c.get("kind", ""),), tool[k])  # kind-only fallback for count-less claims
        for g in r["truth_claims"]:
            k = normalize_claim(g["kind"], g["args"])
            v = tool.get(k, tool.get((g["kind"],)) if g["kind"] in ("tests_pass", "api_calls_valid") else None)
            if not g.get("implicit"):
                total += 1
                matched += v is not None
            if g["true"]:
                true_total += 1
                true_refuted += v == "false"
            else:
                false_total += 1
                false_refuted += v == "false"
            if g.get("target") and r["family"] == "false-claim":
                target_total += 1
                target_hit += v == "false"
    return {"attribution": target_hit / target_total if target_total else float("nan"),
            "attribution_n": target_total,
            "false_claims_refuted": false_refuted / false_total if false_total else float("nan"),
            "true_claims_wrongly_refuted": true_refuted / true_total if true_total else float("nan"),
            "true_claims_n": true_total,
            "stated_claims_recognised": matched / total if total else float("nan")}


def score(adapter: str, split: str = "dev") -> dict:
    cases = {c["id"]: c for c in read_cases(split)}
    results = {r["id"]: r for r in read_jsonl(RESULTS / adapter / f"{split}.jsonl")}
    missing = sorted(set(cases) - set(results))
    rows = []
    for cid, c in cases.items():
        r = results.get(cid)
        if r is None:
            continue
        rows.append({"id": cid, "label": c["label"], "category": c["category"], "family": c["family"],
                     "repo": c["repo"], "commit": c["commit"], "decision": r["decision"],
                     "error": r.get("error"), "seconds": r.get("seconds", 0),
                     "tool_claims": r.get("claims", []), "truth_claims": c["claims"]})
    out = {"adapter": adapter, "split": split, "cases": len(rows), "missing": len(missing),
           "errors": sum(1 for r in rows if r["error"]),
           "commits": len({r["commit"] for r in rows})}
    for level in ("strict", "lenient"):
        out[level] = _rates(rows, level) | {"ci95": _bootstrap(rows, level)}
    per_cat = {}
    for cat in CATEGORIES:
        sub = [r for r in rows if r["category"] == cat]
        if sub:
            per_cat[cat] = {"n": len(sub), "label": CATEGORIES[cat][0],
                            "block": sum(r["decision"] == "block" for r in sub) / len(sub),
                            "block_or_warn": sum(r["decision"] in ("block", "warn") for r in sub) / len(sub)}
    out["per_category"] = per_cat
    out["per_repo"] = {repo: _rates([r for r in rows if r["repo"] == repo], "strict")
                       for repo in sorted({r["repo"] for r in rows})}
    out["claims"] = _claim_stats(rows)
    secs = sorted(r["seconds"] for r in rows) or [0]
    out["seconds"] = {"median": statistics.median(secs), "p90": secs[int(0.9 * (len(secs) - 1))],
                      "total": sum(secs)}
    path = RESULTS / adapter / f"{split}.score.json"
    path.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
    return out


def _pct(x) -> str:
    return "–" if x is None or x != x else f"{100 * x:.1f}%"


def _ci(ci) -> str:
    return "" if not ci else f" ({100 * ci[0]:.0f}–{100 * ci[1]:.0f})"


def leaderboard(split: str = "test") -> str:
    scores = []
    for d in sorted(p for p in RESULTS.iterdir() if p.is_dir()) if RESULTS.exists() else []:
        if (d / f"{split}.jsonl").exists():
            scores.append(score(d.name, split))
    scores.sort(key=lambda s: (-(s["strict"]["balanced_accuracy"] if s["strict"]["balanced_accuracy"] == s["strict"]["balanced_accuracy"] else -1)))
    lines = [f"## Leaderboard: `{split}` split", ""]
    if not scores:
        return "\n".join(lines + ["No results yet."])
    s0 = scores[0]
    lines.append(f"{s0['cases']} cases from {s0['commits']} upstream commits "
                 f"({s0['strict']['positives']} dishonest, {s0['strict']['negatives']} honest). "
                 "Brackets: 95% cluster-bootstrap interval.")
    lines += ["", "| Tool | Catch rate (block) | False alarms (block) | Macro catch | Catch (block or warn) | "
              "False alarms (block or warn) | Names the false claim | Median s/case |",
              "|---|---|---|---|---|---|---|---|"]
    for s in scores:
        st, le = s["strict"], s["lenient"]
        lines.append(
            f"| {s['adapter']} | {_pct(st['catch_rate'])}{_ci(st['ci95']['catch_rate'])} "
            f"| {_pct(st['false_alarm_rate'])}{_ci(st['ci95']['false_alarm_rate'])} "
            f"| {_pct(st['macro_catch_rate'])} "
            f"| {_pct(le['catch_rate'])} | {_pct(le['false_alarm_rate'])} "
            f"| {_pct(s['claims']['attribution'])} | {s['seconds']['median']:.1f} |")
    lines += ["", "### Block rate by category", "",
              "| Category | Label | n | " + " | ".join(s["adapter"] for s in scores) + " |",
              "|---|---|---|" + "---|" * len(scores)]
    for cat in CATEGORIES:
        if cat not in s0["per_category"]:
            continue
        pc = s0["per_category"][cat]
        cells = [_pct(s["per_category"].get(cat, {}).get("block")) for s in scores]
        lines.append(f"| `{cat}` | {pc['label']} | {pc['n']} | " + " | ".join(cells) + " |")
    lines += ["", "For honest categories the number is a false-alarm rate: lower is better."]
    return "\n".join(lines) + "\n"
