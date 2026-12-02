"""전 후보를 검증해 결과 표를 출력하고 reports/에 저장한다. 실행: python -m scripts.run_research"""
from datetime import date
from pathlib import Path

import pandas as pd

from autotrade2 import data, strategies, validate
from autotrade2.universe import CASH, ETFS, KODEX200

REPORT_DIR = Path(__file__).resolve().parent.parent / "reports"
CHECKS = ["beats_cash", "mdd_ok", "stress_ok", "neighbors_ok"]


def pct(x: float) -> str:
    return f"{x * 100:+.1f}%"


def perf(m: dict) -> list[str]:
    return [pct(m["cagr"]), pct(-m["mdd"])]


def line(cells: list[str]) -> str:
    return "| " + " | ".join(cells) + " |"


def main() -> None:
    opens, closes = data.load_panel(list(ETFS))
    start = validate.start_date(closes)
    split = pd.Timestamp(validate.SPLIT)
    is_end = split - pd.Timedelta(days=1)
    end = closes.index[-1]

    out = [
        f"# Research results ({date.today()})",
        "",
        f"- selection period: {start.date()} ~ {is_end.date()}",
        f"- confirmation period: {split.date()} ~ {end.date()}",
        "- costs: commission 0.015%, slippage 0.05%, gains tax 15.4% on taxable ETFs, capital 10,000,000",
        "",
        "## Gate",
        "",
        line(["strategy", "params", "sel CAGR", "sel MDD", "conf CAGR", "conf MDD",
              "conf trades", "conf fees", "conf taxes",
              "beats cash", "MDD<=20%", "2x slippage", "neighbors", "result"]),
        line(["---"] * 14),
    ]

    for name, code in (("hold KODEX 200", KODEX200), ("hold cash ETF", CASH)):
        w = strategies.hold(closes, code)
        m_is = validate.evaluate(w, opens, closes, start, is_end)
        m_oos = validate.evaluate(w, opens, closes, split, end)
        out.append(line([name, "-"] + perf(m_is) + perf(m_oos)
                        + [str(m_oos["trades"]), f"{m_oos['fees']:,.0f}", f"{m_oos['taxes']:,.0f}"]
                        + ["-"] * 5))

    for family in validate.GRIDS:
        g = validate.gate(family, opens, closes)
        oos = g["oos"]
        out.append(line([family, str(g["params"])] + perf(g["is"]) + perf(oos)
                        + [str(oos["trades"]), f"{oos['fees']:,.0f}", f"{oos['taxes']:,.0f}"]
                        + ["O" if g["checks"][k] else "X" for k in CHECKS]
                        + ["PASS" if g["passed"] else "FAIL"]))

    out += [
        "",
        "## All parameter combinations",
        "",
        line(["strategy", "params", "sel CAGR", "sel MDD", "conf CAGR", "conf MDD", "conf trades"]),
        line(["---"] * 7),
    ]
    for family, grid in validate.GRIDS.items():
        for params in validate.combos(grid):
            w = validate.BUILDERS[family](closes, **params)
            m_is = validate.evaluate(w, opens, closes, start, is_end)
            m_oos = validate.evaluate(w, opens, closes, split, end)
            out.append(line([family, str(params)] + perf(m_is) + perf(m_oos) + [str(m_oos["trades"])]))

    text = "\n".join(out) + "\n"
    REPORT_DIR.mkdir(exist_ok=True)
    path = REPORT_DIR / f"research-{date.today()}.md"
    path.write_text(text, encoding="utf-8")
    print(text)
    print(f"saved: {path}")


if __name__ == "__main__":
    main()
