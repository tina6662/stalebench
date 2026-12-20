"""Paper figures (static, print-oriented; one sequential hue, recessive axes)."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

TEXT, MUTED, GRID = "#191919", "#666666", "#e5e5e5"
BLUE = "#257de0"
SEQ = LinearSegmentedColormap.from_list("seq", ["#f4f8fd", "#9cc3f0", "#257de0", "#0b3d78"])

CAT_ORDER = ["full", "rounded", "apa", "percent", "integer", "p_threshold", "derived", "claim"]
CAT_LABELS = {
    "full": "full precision", "rounded": "rounded", "apa": "APA bare", "percent": "percent",
    "integer": "integer", "p_threshold": "p < .001", "derived": "derived", "claim": "claim word",
}

plt.rcParams.update({
    "font.family": "serif", "font.size": 9, "axes.edgecolor": MUTED, "axes.labelcolor": TEXT,
    "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT, "pdf.fonttype": 42,
})


def recall_heatmap(metrics: dict, order: list[str], labels: dict, out: Path) -> None:
    cats = [c for c in CAT_ORDER if c in metrics["benchmark"]["by_category"]]
    counts = metrics["benchmark"]["by_category"]
    grid = [[metrics["methods"][m]["recall_by_category"].get(c, float("nan")) for c in cats]
            for m in order]
    fig, ax = plt.subplots(figsize=(6.3, 0.32 * len(order) + 0.9))
    ax.imshow(grid, cmap=SEQ, vmin=0, vmax=1, aspect="auto")
    for i, row in enumerate(grid):
        for j, v in enumerate(row):
            ax.text(j, i, f"{v:.2f}".replace("0.", ".") if v < 1 else "1", ha="center",
                    va="center", fontsize=8, color="white" if v > 0.6 else TEXT)
    ax.set_xticks(range(len(cats)),
                  [f"{CAT_LABELS[c]}\n(n={counts[c][1]})" for c in cats], fontsize=7.5)
    ax.set_yticks(range(len(order)), [labels[m] for m in order])
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.xaxis.tick_top()
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight", metadata={"CreationDate": None})
    plt.close(fig)


def pr_plot(metrics: dict, order: list[str], labels: dict, out: Path) -> None:
    fig, ax = plt.subplots(figsize=(5.2, 3.4))
    for m in order:
        a = metrics["methods"][m]
        p, r = a["precision"], a["recall"]
        ax.errorbar(r, p, xerr=[[r - a["recall_ci"][0]], [a["recall_ci"][1] - r]],
                    yerr=[[p - a["precision_ci"][0]], [a["precision_ci"][1] - p]],
                    fmt="o", ms=5, color=BLUE, ecolor="#9cc3f0", elinewidth=1.5, capsize=0,
                    markeredgecolor="white", markeredgewidth=1)
        ax.annotate(labels[m], (r, p), xytext=(5, -9 if m in ("sc_tagged", "union") else 4),
                    textcoords="offset points", fontsize=7.5, color=TEXT)
    ax.set_xlabel("Recall (stale mentions found)")
    ax.set_ylabel("Precision")
    ax.set_xlim(0, 1.08)
    lo = min(metrics["methods"][m]["precision_ci"][0] for m in order)
    ax.set_ylim(max(0, lo - 0.03), 1.01)
    ax.grid(color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight", metadata={"CreationDate": None})
    plt.close(fig)


def make_all(metrics: dict, order: list[str], labels: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    recall_heatmap(metrics, order, labels, out_dir / "recall_by_category.pdf")
    pr_plot(metrics, order, labels, out_dir / "precision_recall.pdf")
