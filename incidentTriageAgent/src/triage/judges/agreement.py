"""Agreement between two sets of binary labels (judge vs human)."""

from __future__ import annotations


def agreement(human: list[bool], judge: list[bool]) -> dict:
    n = len(human)
    tp = sum(h and j for h, j in zip(human, judge, strict=True))
    tn = sum((not h) and (not j) for h, j in zip(human, judge, strict=True))
    fp = sum((not h) and j for h, j in zip(human, judge, strict=True))  # judge too lenient
    fn = sum(h and (not j) for h, j in zip(human, judge, strict=True))  # judge too strict
    po = (tp + tn) / n if n else 0.0
    ph, pj = (tp + fn) / n if n else 0.0, (tp + fp) / n if n else 0.0
    pe = ph * pj + (1 - ph) * (1 - pj)
    kappa = (po - pe) / (1 - pe) if pe < 1 else (1.0 if po == 1 else 0.0)
    return {"n": n, "agree": po, "kappa": kappa, "tp": tp, "tn": tn, "fp": fp, "fn": fn,
            "human_pass": ph, "judge_pass": pj}  # fmt: skip
