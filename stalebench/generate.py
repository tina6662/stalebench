"""Generate StaleBench: manuscripts written from an old analysis, plus the re-analysis.

Each instance simulates a small two-group study with a continuous predictor, runs the
analysis twice (before / after a realistic change: excluding careless responders, fixing
a data-entry bug, or adding late participants), writes a LaTeX manuscript from the OLD
results, and records for every number or claim in the text whether it must change.

Ground truth is decided by rendering: a mention is stale iff the new value, written in the
mention's own format (precision, percent, APA bare decimal, p-threshold), differs from
the text. A value that changed but still rounds to the same text is NOT stale.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import numpy as np
from scipy import stats

# --------------------------------------------------------------------------- rendering


def fmt(value: float, decimals: int, *, scale: int = 1, bare: bool = False) -> str:
    """Half-up rounding as papers report it; `bare` drops the leading zero (APA)."""
    q = (Decimal(str(value)) * scale).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    if q == 0:
        q = abs(q)
    s = f"{q:.{decimals}f}"
    if bare:
        s = s.replace("0.", ".", 1) if s.startswith(("0.", "-0.")) else s
    return s


def fmt_p(p: float) -> tuple[str, str]:
    """(operator, literal) for an APA p-value."""
    if p < 0.001:
        return "<", ".001"
    return "=", fmt(p, 3, bare=True)


def strength(r: float) -> str:
    a = abs(r)
    return "strongly" if a >= 0.5 else "moderately" if a >= 0.3 else "weakly"


def significance(p: float) -> str:
    return "statistically significant" if p < 0.05 else "not statistically significant"


# --------------------------------------------------------------------------- simulation

DOMAINS = [
    dict(pop="undergraduates", A="tutored students", B="control students", y="exam score",
         x="weekly study hours", thing="studying more than ten hours per week",
         base=68.0, sd=9.0, x_mu=9.0, x_sd=3.5, x_cut=10.0, unit="points"),
    dict(pop="adults", A="app users", B="non-users", y="well-being score",
         x="daily step count (thousands)", thing="walking more than 8,000 steps per day",
         base=3.6, sd=0.8, x_mu=7.0, x_sd=2.5, x_cut=8.0, unit="points"),
    dict(pop="nurses", A="day-shift nurses", B="night-shift nurses", y="sleep-quality score",
         x="years of experience", thing="more than five years of experience",
         base=14.0, sd=3.2, x_mu=6.0, x_sd=3.0, x_cut=5.0, unit="points"),
    dict(pop="high-school students", A="bilingual students", B="monolingual students",
         y="vocabulary score", x="daily reading minutes",
         thing="reading at least 30 minutes per day",
         base=42.0, sd=7.5, x_mu=28.0, x_sd=12.0, x_cut=30.0, unit="points"),
]

KEY_DESCRIPTIONS = {
    "n": "final sample size (participants)",
    "n_a": "participants in group A",
    "n_b": "participants in group B",
    "df": "degrees of freedom (n - 2), used for both the t-test and the correlation",
    "mean_a": "mean outcome, group A",
    "mean_b": "mean outcome, group B",
    "sd_a": "SD of outcome, group A",
    "sd_b": "SD of outcome, group B",
    "t": "t statistic, group A vs. group B",
    "p_t": "p-value of the t-test",
    "d": "Cohen's d (pooled SD)",
    "ci_low": "95% CI of mean difference (A - B), lower bound",
    "ci_high": "95% CI of mean difference (A - B), upper bound",
    "r": "Pearson r between predictor and outcome",
    "p_r": "p-value of the correlation",
    "share": "proportion of participants above the predictor cut-off (0-1)",
}


def analyse(group: np.ndarray, x: np.ndarray, y: np.ndarray, x_cut: float) -> dict[str, float]:
    a, b = y[group == 1], y[group == 0]
    na, nb = len(a), len(b)
    t, p_t = stats.ttest_ind(a, b)
    sp = math.sqrt(((na - 1) * a.var(ddof=1) + (nb - 1) * b.var(ddof=1)) / (na + nb - 2))
    diff = a.mean() - b.mean()
    se = sp * math.sqrt(1 / na + 1 / nb)
    tcrit = stats.t.ppf(0.975, na + nb - 2)
    r, p_r = stats.pearsonr(x, y)
    return {
        "n": int(na + nb), "n_a": int(na), "n_b": int(nb), "df": int(na + nb - 2),
        "mean_a": float(a.mean()), "mean_b": float(b.mean()),
        "sd_a": float(a.std(ddof=1)), "sd_b": float(b.std(ddof=1)),
        "t": float(t), "p_t": float(p_t), "d": float(diff / sp),
        "ci_low": float(diff - tcrit * se), "ci_high": float(diff + tcrit * se),
        "r": float(r), "p_r": float(p_r), "share": float(np.mean(x > x_cut)),
    }


def simulate(rng: np.random.Generator, dom: dict) -> tuple[str, dict, dict, dict]:
    """Return scenario name, old results, new results, scenario details."""
    n = int(rng.integers(50, 220))
    d_true = rng.uniform(0.15, 0.6)
    rho = rng.uniform(0.2, 0.6)
    group = rng.integers(0, 2, n)
    xz = rng.standard_normal(n)
    noise = rng.standard_normal(n)
    yz = rho * xz + math.sqrt(1 - rho**2) * noise + d_true * group
    x = dom["x_mu"] + dom["x_sd"] * xz
    y = dom["base"] + dom["sd"] * yz
    scenario = str(rng.choice(["exclude", "bugfix", "add"], p=[0.4, 0.3, 0.3]))
    detail: dict = {"scenario": scenario}

    if scenario == "exclude":
        # careless responders: their outcome is noise; the old analysis kept them
        k = int(rng.integers(3, 16))
        idx = rng.choice(n, k, replace=False)
        y_old = y.copy()
        y_old[idx] = dom["base"] + dom["sd"] * rng.uniform(-2.5, 2.5, k)
        keep = np.ones(n, bool)
        keep[idx] = False
        old = analyse(group, x, y_old, dom["x_cut"])
        new = analyse(group[keep], x[keep], y[keep], dom["x_cut"])
        detail["excluded"] = k
    elif scenario == "bugfix":
        # a few predictor values were entered in the wrong unit (x10)
        k = int(rng.integers(2, 7))
        idx = rng.choice(n, k, replace=False)
        x_old = x.copy()
        x_old[idx] = x[idx] * 10
        old = analyse(group, x_old, y, dom["x_cut"])
        new = analyse(group, x, y, dom["x_cut"])
        detail["fixed_values"] = k
    else:
        k = int(rng.integers(6, 25))
        g2 = rng.integers(0, 2, k)
        xz2 = rng.standard_normal(k)
        yz2 = rho * xz2 + math.sqrt(1 - rho**2) * rng.standard_normal(k) + d_true * g2
        old = analyse(group, x, y, dom["x_cut"])
        new = analyse(np.r_[group, g2], np.r_[x, dom["x_mu"] + dom["x_sd"] * xz2],
                      np.r_[y, dom["base"] + dom["sd"] * yz2], dom["x_cut"])
        detail["added"] = k
    return scenario, old, new, detail


# --------------------------------------------------------------------------- manuscript


@dataclass
class Mention:
    line: int
    literal: str  # exactly as printed in the old manuscript (number without \%, or a word)
    new_literal: str
    key: str  # tracked key, "diff" (derived, untracked), or "distractor"
    category: str  # see CATEGORIES
    stale: bool
    tracked: bool
    old_value: float | None = None
    new_value: float | None = None


CATEGORIES = {
    "full": "decimal at the precision reported in Results / table",
    "rounded": "decimal re-reported at lower precision (Abstract, Discussion)",
    "apa": "APA bare decimal (r = .41, p = .012)",
    "percent": "proportion written as a percentage",
    "integer": "integer count (N, group n, df)",
    "p_threshold": "p < .001 threshold form",
    "derived": "number computed by hand from tracked values (mean difference)",
    "claim": "wording whose truth depends on a number (significant, strongly)",
    "collision": "distractor: a cited number equal to an old value",
    "filler": "distractor (long variant): prior-work and questionnaire numbers",
}


class Doc:
    """Builds a manuscript line by line, recording every mention."""

    def __init__(self, old: dict, new: dict):
        self.old, self.new = old, new
        self.lines: list[str] = []
        self.mentions: list[Mention] = []
        self._cur: list[str] = []
        self._pending: list[dict] = []

    def text(self, s: str) -> "Doc":
        self._cur.append(s)
        return self

    def num(self, key: str, category: str, decimals: int = 2, *, scale: int = 1,
            bare: bool = False, old: float | None = None, new: float | None = None,
            tracked: bool = True) -> "Doc":
        ov = self.old[key] if old is None else old
        nv = self.new[key] if new is None else new
        if category == "integer":
            o, n = str(int(ov)), str(int(nv))
        else:
            o, n = fmt(ov, decimals, scale=scale, bare=bare), fmt(nv, decimals, scale=scale, bare=bare)
        self._cur.append(o + (r"\%" if scale == 100 else ""))
        self._pending.append(dict(literal=o, new_literal=n, key=key, category=category,
                                  stale=o != n, tracked=tracked, old_value=ov, new_value=nv))
        return self

    def p(self, key: str) -> "Doc":
        (op_o, lit_o), (op_n, lit_n) = fmt_p(self.old[key]), fmt_p(self.new[key])
        self._cur.append(f"{op_o} {lit_o}")
        cat = "p_threshold" if op_o == "<" else "apa"
        self._pending.append(dict(literal=lit_o, new_literal=f"{op_n} {lit_n}" if op_n != op_o else lit_n,
                                  key=key, category=cat, stale=(op_o, lit_o) != (op_n, lit_n),
                                  tracked=True, old_value=self.old[key], new_value=self.new[key]))
        return self

    def claim(self, key: str, fn) -> "Doc":
        o, n = fn(self.old[key]), fn(self.new[key])
        self._cur.append(o)
        word = o.split()[-1] if fn is significance else o
        self._pending.append(dict(literal=word, new_literal=n, key=key, category="claim",
                                  stale=o != n, tracked=False,
                                  old_value=self.old[key], new_value=self.new[key]))
        return self

    def distractor(self, literal: str, category: str) -> "Doc":
        self._cur.append(literal)
        self._pending.append(dict(literal=literal, new_literal=literal, key="distractor",
                                  category=category, stale=False, tracked=False))
        return self

    def end(self) -> "Doc":
        self.lines.append("".join(self._cur))
        ln = len(self.lines)
        self.mentions += [Mention(line=ln, **m) for m in self._pending]
        self._cur, self._pending = [], []
        return self

    def raw(self, s: str) -> "Doc":
        return self.text(s).end()


SURNAMES = ["Chen", "Garcia", "Kim", "Okafor", "Novak", "Silva", "Lindqvist", "Haddad",
            "Moreau", "Tanaka", "Walker", "Rossi", "Nguyen", "Fischer", "Patel", "Ivanova"]


def introduction(frng: np.random.Generator, doc: Doc, dom: dict, n_par: int = 30) -> None:
    """Long-document variant: prior-work paragraphs dense with numbers that are NOT results
    of this analysis (they never change, but can coincide with an old value)."""
    x, y = dom["x"], dom["y"]

    def d(lit):  # a filler number
        doc.distractor(lit, "filler")

    doc.raw(r"\section{Introduction}")
    for _ in range(n_par):
        for _ in range(3):
            kind = int(frng.integers(4))
            au, yr = str(frng.choice(SURNAMES)), int(frng.integers(2005, 2025))
            if kind == 0:
                lo = frng.uniform(0.05, 0.45)
                doc.text(f"{au} et al. ({yr}) surveyed ")
                d(str(int(frng.integers(40, 900))))
                doc.text(f" participants and reported r = ")
                d(fmt(lo + 0.1, 2, bare=True))
                doc.text(f" between {x} and {y}, 95\\% CI [")
                d(fmt(lo, 2, bare=True)); doc.text(", "); d(fmt(lo + 0.2, 2, bare=True))
                doc.text("]. ")
            elif kind == 1:
                doc.text("A meta-analysis of ")
                d(str(int(frng.integers(8, 60))))
                doc.text(f" studies by {au} ({yr}) estimated a pooled effect of d = ")
                d(fmt(frng.uniform(0.1, 0.8), 2))
                doc.text(", with I$^2$ = ")
                d(fmt(frng.uniform(10, 85), 1) + "\\%")
                doc.text(". ")
            elif kind == 2:
                doc.text(f"In a cohort followed for ")
                d(str(int(frng.integers(2, 15))))
                doc.text(f" years ({au}, {yr}), ")
                d(fmt(frng.uniform(0.1, 0.7), 1, scale=100) + "\\%")
                doc.text(f" of participants changed groups, and the mean {y} moved from ")
                m1 = dom["base"] + dom["sd"] * frng.uniform(-1, 1)
                d(fmt(m1, 2)); doc.text(" to "); d(fmt(m1 + dom["sd"] * frng.uniform(-0.4, 0.4), 2))
                doc.text(". ")
            else:
                r2 = frng.uniform(0.02, 0.35)
                doc.text(f"{au} ({yr}) found that {x} explained ")
                d(fmt(r2, 1, scale=100) + "\\%")
                doc.text(" of the variance in " + y + " (R$^2$ = ")
                d(fmt(r2, 3, bare=True))
                doc.text("). ")
        doc.end()


def loadings_table(frng: np.random.Generator, doc: Doc, n_items: int = 12) -> None:
    doc.raw(r"\begin{table}[h]\centering")
    doc.raw(r"\begin{tabular}{lrrr}")
    doc.raw(r"Item & Loading & M & SD \\\\")
    for i in range(1, n_items + 1):
        doc.text(f"Item {i} & ")
        doc.distractor(fmt(frng.uniform(0.4, 0.9), 2), "filler")
        doc.text(" & ")
        doc.distractor(fmt(frng.uniform(2.5, 5.8), 2), "filler")
        doc.text(" & ")
        doc.distractor(fmt(frng.uniform(0.7, 1.9), 2), "filler")
        doc.text(r" \\\\").end()
    doc.raw(r"\end{tabular}")
    doc.raw(r"\end{table}")


def write_manuscript(rng: np.random.Generator, dom: dict, old: dict, new: dict,
                     detail: dict, frng: np.random.Generator | None = None) -> Doc:
    diff_o, diff_n = old["mean_a"] - old["mean_b"], new["mean_a"] - new["mean_b"]
    year = int(rng.integers(2019, 2026))
    doc = Doc(old, new)
    A, B, x, y = dom["A"], dom["B"], dom["x"], dom["y"]

    doc.raw(r"\documentclass{article}")
    doc.raw(r"\begin{document}")
    doc.raw(r"\begin{abstract}")
    (doc.text("We surveyed ").num("n", "integer").text(f" {dom['pop']}. {A.capitalize()} and {B} "
              "differed in " + y + " (M = ").num("mean_a", "rounded", 1).text(" vs. ")
     .num("mean_b", "rounded", 1).text(f"), and {x} was ").claim("r", strength)
     .text(f" associated with {y} (r = ").num("r", "apa", 2, bare=True).text("). About ")
     .num("share", "percent", 0, scale=100).text(f" of participants reported {dom['thing']}.").end())
    doc.raw(r"\end{abstract}")
    if frng is not None:
        introduction(frng, doc, dom)
    doc.raw(r"\section{Method}")
    (doc.text(f"Data were collected in {year}. The final sample comprised ").num("n", "integer")
     .text(" participants (").num("n_a", "integer").text(f" {A} and ").num("n_b", "integer")
     .text(f" {B}). The {y} was measured with a 12-item questionnaire on a 1--7 scale.").end())
    doc.raw(r"Significance was assessed at $\alpha$ = .05 (two-sided).")
    doc.raw(r"\section{Results}")
    (doc.text(f"{A.capitalize()} (M = ").num("mean_a", "full").text(", SD = ").num("sd_a", "full")
     .text(f") were compared with {B} (M = ").num("mean_b", "full").text(", SD = ")
     .num("sd_b", "full").text("), t(").num("df", "integer").text(") = ").num("t", "full").text(", p ").p("p_t")
     .text(", d = ").num("d", "full").text(r", 95\% CI [").num("ci_low", "full").text(", ")
     .num("ci_high", "full").text("].").end())
    (doc.text("The difference of ").num("diff", "derived", 2, old=diff_o, new=diff_n, tracked=False)
     .text(f" {dom['unit']} was ").claim("p_t", significance).text(".").end())
    (doc.text(f"{x.capitalize()} correlated with {y}, r(").num("df", "integer").text(") = ")
     .num("r", "apa", 3, bare=True).text(", p ").p("p_r").text(".").end())
    (doc.text("In total, ").num("share", "percent", 1, scale=100)
     .text(f" of participants reported {dom['thing']}.").end())
    doc.raw(r"\begin{table}[h]\centering")
    doc.raw(r"\begin{tabular}{lrrr}")
    doc.raw(r"Group & n & M & SD \\")
    (doc.text(f"{A.capitalize()} & ").num("n_a", "integer").text(" & ").num("mean_a", "full")
     .text(" & ").num("sd_a", "full").text(r" \\").end())
    (doc.text(f"{B.capitalize()} & ").num("n_b", "integer").text(" & ").num("mean_b", "full")
     .text(" & ").num("sd_b", "full").text(r" \\").end())
    doc.raw(r"\end{tabular}")
    doc.raw(r"\end{table}")
    if frng is not None:
        doc.raw("Item loadings and descriptives of the questionnaire are shown below.")
        loadings_table(frng, doc)
    doc.raw(r"\section{Discussion}")
    (doc.text(f"{A.capitalize()} and {B} differed by ")
     .num("diff", "derived", 1, old=diff_o, new=diff_n, tracked=False)
     .text(f" {dom['unit']}, and {x} was ").claim("r", strength).text(f" related to {y} (r = ")
     .num("r", "apa", 2, bare=True).text(").").end())
    if rng.random() < 0.5:
        # A cited number that happens to equal the OLD r as printed: a trap for value matching.
        old_r2, new_r2 = fmt(old["r"], 2, bare=True), fmt(new["r"], 2, bare=True)
        cited = old_r2 if old_r2 != new_r2 else fmt(rng.uniform(0.2, 0.6), 2, bare=True)
        (doc.text("This is in line with the r = ").distractor(cited, "collision")
         .text(r" reported in a prior meta-analysis \cite{prior}.").end())
    doc.raw(r"\end{document}")
    return doc


# --------------------------------------------------------------------------- driver


def registry(old: dict, new: dict) -> dict:
    """stalecheck-style history: every tracked key with its old then new value."""
    out = {}
    for k in old:
        hist = [{"value": old[k], "commit": "old", "source": "analysis.py"}]
        if new[k] != old[k]:
            hist.append({"value": new[k], "commit": "new", "source": "analysis.py"})
        out[k] = hist
    return out


def tagged_text(doc: Doc) -> str:
    r"""The same manuscript with every tracked number wrapped in \sv{key}{...}."""
    lines = list(doc.lines)
    by_line: dict[int, list[Mention]] = {}
    for m in doc.mentions:
        if m.tracked:
            by_line.setdefault(m.line, []).append(m)
    for ln, ms in by_line.items():
        s, pos, out = lines[ln - 1], 0, []
        for m in ms:  # mentions are in left-to-right order
            i = s.index(m.literal, pos)
            out.append(s[pos:i] + rf"\sv{{{m.key}}}{{{m.literal}}}")
            pos = i + len(m.literal)
        lines[ln - 1] = "".join(out) + s[pos:]
    return "\n".join(lines) + "\n"


def make_instance(seed: int, long: bool = False) -> dict:
    rng = np.random.default_rng(seed)
    # Filler uses its own stream, so the short and long variants share the same study.
    frng = np.random.default_rng(seed + 1_000_000) if long else None
    dom = DOMAINS[int(rng.integers(len(DOMAINS)))]
    scenario, old, new, detail = simulate(rng, dom)
    doc = write_manuscript(rng, dom, old, new, detail, frng)
    return {
        "id": f"{'long' if long else 'doc'}{seed:03d}",
        "long": long,
        "seed": seed,
        "domain": dom["pop"],
        "scenario": scenario,
        "detail": detail,
        "old": old,
        "new": new,
        "key_descriptions": KEY_DESCRIPTIONS,
        "manuscript": "\n".join(doc.lines) + "\n",
        "manuscript_tagged": tagged_text(doc),
        "registry": registry(old, new),
        "mentions": [asdict(m) for m in doc.mentions],
    }


def generate(n_docs: int, out_dir: Path, base_seed: int = 0, long: bool = False) -> list[dict]:
    out_dir.mkdir(parents=True, exist_ok=True)
    docs = [make_instance(base_seed + i, long) for i in range(n_docs)]
    for d in docs:
        (out_dir / f"{d['id']}.json").write_text(json.dumps(d, indent=1) + "\n")
        (out_dir / f"{d['id']}.tex").write_text(d["manuscript"])
    return docs


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="data/stalebench")
    ap.add_argument("--long", action="store_true")
    a = ap.parse_args()
    docs = generate(a.n, Path(a.out), a.seed, a.long)
    stale = sum(m["stale"] for d in docs for m in d["mentions"])
    total = sum(len(d["mentions"]) for d in docs)
    print(f"{len(docs)} documents, {total} mentions, {stale} stale")
