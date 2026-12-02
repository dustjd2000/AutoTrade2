# Research results (2026-11-17)

- selection period: 2012-02-22 ~ 2019-12-31
- confirmation period: 2020-01-01 ~ 2026-11-17
- costs: commission 0.015%, slippage 0.05%, gains tax 15.4% on taxable ETFs, capital 10,000,000

## Gate

| strategy | params | sel CAGR | sel MDD | conf CAGR | conf MDD | conf trades | conf fees | conf taxes | beats cash | MDD<=20% | 2x slippage | neighbors | result |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hold KODEX 200 | - | +2.9% | -23.1% | +17.5% | -46.9% | 1 | 6,058 | 0 | - | - | - | - | - |
| hold cash ETF | - | +1.6% | -2.2% | +1.8% | -2.1% | 1 | 3,204 | 231,277 | - | - | - | - | - |
| trend | {'n': 120} | -0.7% | -30.3% | +18.3% | -50.4% | 95 | 295,838 | 94,765 | O | X | X | O | FAIL |
| momentum | {'lookback_months': 6, 'top_k': 1} | +11.4% | -27.3% | +21.9% | -41.9% | 37 | 96,575 | 1,721,609 | O | X | X | O | FAIL |
| rebound | {'threshold': 5} | +0.2% | -7.9% | +1.7% | -22.1% | 52 | 86,950 | 0 | X | X | X | O | FAIL |

## All parameter combinations

| strategy | params | sel CAGR | sel MDD | conf CAGR | conf MDD | conf trades |
| --- | --- | --- | --- | --- | --- | --- |
| trend | {'n': 60} | -1.8% | -28.7% | +19.4% | -28.6% | 219 |
| trend | {'n': 120} | -0.7% | -30.3% | +18.3% | -50.4% | 95 |
| trend | {'n': 200} | -4.1% | -36.0% | +18.8% | -40.8% | 67 |
| momentum | {'lookback_months': 3, 'top_k': 1} | +7.8% | -36.6% | +11.4% | -40.8% | 69 |
| momentum | {'lookback_months': 3, 'top_k': 2} | +6.9% | -24.0% | +16.8% | -29.8% | 109 |
| momentum | {'lookback_months': 6, 'top_k': 1} | +11.4% | -27.3% | +21.9% | -41.9% | 37 |
| momentum | {'lookback_months': 6, 'top_k': 2} | +8.7% | -24.8% | +18.8% | -28.8% | 82 |
| momentum | {'lookback_months': 12, 'top_k': 1} | +1.2% | -48.4% | +11.4% | -46.9% | 37 |
| momentum | {'lookback_months': 12, 'top_k': 2} | +7.2% | -33.2% | +12.0% | -39.5% | 58 |
| rebound | {'threshold': 5} | +0.2% | -7.9% | +1.7% | -22.1% | 52 |
| rebound | {'threshold': 10} | -1.3% | -12.9% | +1.9% | -22.9% | 90 |
| rebound | {'threshold': 15} | -1.7% | -19.1% | +2.7% | -23.0% | 120 |
