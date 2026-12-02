"""모의투자 실행 설정."""

# 1단계 2차 검증을 통과한 후보 (reports/research-2026-11-17.md)
STRATEGY = ("trend_vol", {"n": 120, "target_vol": 0.15})

BAND = 0.05             # 목표와 현재의 차이가 순자산의 5% 미만이면 주문하지 않는다
FILL_POLLS = 30         # 체결 확인 횟수
FILL_POLL_SECONDS = 2   # 체결 확인 간격 → 최대 60초 대기
COMMISSION = 0.00015       # 실전 매매 수수료. 매수 수량을 정할 때 남겨 둔다
# 모의투자 서버는 매수 때 수수료·제세금을 약 0.35% 잡는다
# (2026-11-18 주문 4,997,080원에 주문가능금액이 17,480원 더 줄어든 것으로 확인)
MOCK_COMMISSION = 0.0035
COMMISSIONS = {"mock": MOCK_COMMISSION, "live": COMMISSION}
