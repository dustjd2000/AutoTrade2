# AutoTrade2

국내 상장 ETF를 하루 한 번 목표 비중에 맞춰 리밸런싱하는 자동매매 프로그램입니다.
키움증권 REST API로 주문하며, 모의투자와 실투자를 모두 지원합니다.

> 실제 돈이 오가는 프로그램입니다. 실투자 전에 모의투자로 충분히 확인하세요.
> 이 저장소의 어떤 내용도 투자 권유가 아닙니다.

## 전략

`trend_vol`: 추세 필터에 변동성 조절을 더한 전략입니다 (`autotrade2/config.py`).

1. **추세 필터**: KODEX 200 종가가 120일 이동평균보다 높으면 KODEX 200을, 낮으면 KODEX 단기채권을 보유합니다.
2. **변동성 조절**: 최근 20일 포트폴리오 변동성(연환산)이 15%를 넘으면 그 비율만큼 비중을 줄이고, 줄인 만큼은 현금으로 둡니다.

신호는 **어제 종가까지만** 써서 계산합니다. 오늘 봉은 아직 확정되지 않았기 때문입니다.
전략 후보와 조정값 범위는 검증 전에 고정했고, 2020년 이후 구간에서 아래 조건을 모두 통과한 후보만 씁니다 (`autotrade2/validate.py`).

- 단기채권 보유보다 연수익률이 높을 것
- 최대 낙폭(MDD) 20% 이하
- 슬리피지를 2배로 잡아도 위 두 조건을 통과할 것
- 이웃 조정값에서도 단기채권보다 나을 것

## 매매 규칙

- 거래일 **09:10~15:00** 사이에 하루 한 번 실행합니다.
- 순서는 **매도 → 체결 확인 → 매수 → 장부 기록**입니다.
  - 매도는 시장가, 매수는 현재가보다 0.3% 높은 지정가로 냅니다.
  - 체결을 최대 60초 기다린 뒤 남은 수량은 취소합니다.
- 목표 비중과 현재 비중의 차이가 순자산의 **5% 미만**이면 주문하지 않습니다.
- 목표 비중이 0이 된 종목은 전량 매도합니다.
- 목표가 직전 실행과 같으면 주문을 내지 않습니다.
- 일부만 체결된 날(`partial`)은 자동으로 다시 시도하지 않습니다. UI의 주문 버튼으로 다시 실행합니다.
- 장중 손절·익절은 없습니다.

### 대상 ETF

| 코드 | 종목 |
|---|---|
| 069500 | KODEX 200 |
| 229200 | KODEX 코스닥150 |
| 133690 | TIGER 미국나스닥100 |
| 143850 | TIGER 미국S&P500선물(H) |
| 132030 | KODEX 골드선물(H) |
| 148070 | KIWOOM 국고채10년 |
| 153130 | KODEX 단기채권 |

현재 전략(`trend_vol`)이 실제로 쓰는 종목은 KODEX 200과 KODEX 단기채권뿐입니다. 나머지는 검증 단계의 다른 후보 전략이 씁니다.
대상 ETF가 아닌 보유 종목은 건드리지 않습니다.

## 설치

Windows와 Python 3.14에서 확인했습니다. UI는 tkinter를 씁니다.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 키 파일

키는 저장소에 넣지 않습니다. 기본 위치는 프로젝트 폴더와 같은 위치에 있는 `AutoTrade Env` 폴더이고,
환경변수 `AUTOTRADE2_KEY_DIR`로 바꿀 수 있습니다. UI 설정 탭에서 입력해도 같은 위치에 저장됩니다.

| 용도 | 파일 |
|---|---|
| 모의투자 | `모의투자_appkey.txt`, `모의투자_secretkey.txt` |
| 실투자 | `kiwoom_appkey.txt`, `kiwoom_secretkey.txt` |
| 메일 보고 (선택) | `구글 이메일 STMP 앱비밀번호.txt` — Gmail 앱 비밀번호 (UI 설정 탭의 "앱 비밀번호"에서 입력하면 이 파일로 저장됩니다) |

## 사용법

```powershell
# UI 실행 (AutoTrade2.bat 을 더블클릭해도 됩니다)
.venv\Scripts\python.exe -m scripts.run_ui

# 하루 한 번 실행 (명령줄). 모드는 UI 설정 탭에서 고른 값을 따릅니다
.venv\Scripts\python.exe -m scripts.trade_day --dry-run   # 주문 없이 판단만
.venv\Scripts\python.exe -m scripts.trade_day             # 모의투자 설정일 때 주문
.venv\Scripts\python.exe -m scripts.trade_day --live      # 실투자 설정일 때 주문 (실수 방지용 확인 플래그)

# 서버 연결 점검 (조회만, 주문 없음)
.venv\Scripts\python.exe -m scripts.check_kiwoom

# 일봉 내려받기, 전략 검증
.venv\Scripts\python.exe -m scripts.fetch_data
.venv\Scripts\python.exe -m scripts.run_research          # 결과는 reports/ 에 저장

# 평일 08:00에 UI를 자동으로 띄우는 작업 스케줄러 등록 / 상태 / 해제
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1 -Status
powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1 -Remove
```

### UI

- **모드**: 모의투자 / 실투자. 실투자는 운용 한도(원)를 정해야 실행됩니다. 계좌 잔고가 한도보다 많아도 한도만큼만 운용합니다.
- **자동 매매**: 모드별로 켜고 끕니다. UI가 켜져 있어야 동작합니다.
- **매매 판단만 보기**: 오늘 사고팔 것을 계산만 하고 주문하지 않습니다.
- **지금 매매 실행**: 자동 매매를 바로 실행합니다.
- **메일 보고**: 보내는 Gmail(앱 비밀번호를 만든 계정), 받는 주소, 앱 비밀번호를 설정 탭에서 입력합니다. 받는 주소를 비우면 보내는 주소로 받고, 보내는 주소를 비우면 보내지 않습니다. Gmail이 로그인을 거부하면 로그에 `auth rejected`로 남습니다.

## 데이터와 기록

`data/` 폴더는 `.gitignore`에 들어 있어 저장소에 올라가지 않습니다.

| 경로 | 내용 |
|---|---|
| `data/daily/` | 네이버 금융에서 받은 일봉 CSV |
| `data/ledger.db` | 모의투자 장부 (SQLite: `runs`, `orders`(주문 시각 포함), `logs`(UI·명령줄 로그)) |
| `data/ledger_live.db` | 실투자 장부 (같은 구조) |
| `data/settings.json` | 모드, 운용 한도, 자동 매매 여부, 메일 주소 |

## 구조

```
autotrade2/
  strategies.py  후보 전략 (날짜별 목표 비중)
  backtest.py    백테스터
  costs.py       수수료·세금·슬리피지
  validate.py    구간 분할, 조정값 선택, 합격 판정
  rebalance.py   목표 비중 → 매도·매수 수량
  trader.py      하루 한 번의 리밸런싱 실행
  kiwoom.py      키움 REST API 클라이언트
  ledger.py      SQLite 장부
  runner.py      스크립트와 UI가 함께 쓰는 실행 함수
  ui.py          tkinter UI
  mailer.py      Gmail 결과 보고
scripts/         실행 스크립트
tests/           pytest
docs/            설계서와 구현 계획
reports/         전략 검증 결과
```

## 테스트

```powershell
.venv\Scripts\python.exe -m pytest -q
```

테스트는 가짜 브로커를 써서 실제 키움 서버를 호출하지 않습니다.
