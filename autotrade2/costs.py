"""비용 모델: 수수료, 슬리피지, 증권거래세, 매매차익 과세."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Costs:
    commission: float = 0.00015  # 매수·매도 금액 각각
    slippage: float = 0.0005     # 시가 대비 불리하게 체결되는 비율
    sell_tax: float = 0.0        # 증권거래세. ETF 0, 주식 0.0020
    gains_tax: float = 0.154     # 과세 ETF의 매매차익

    def buy_price(self, open_: float) -> float:
        return open_ * (1 + self.slippage)

    def sell_price(self, open_: float) -> float:
        return open_ * (1 - self.slippage)

    def fee(self, amount: float) -> float:
        return amount * self.commission

    def sell_taxes(self, amount: float, gain: float, taxable: bool) -> float:
        """매도 한 건의 세금. 손실은 다른 건의 이익과 상계하지 않는다."""
        tax = amount * self.sell_tax
        if taxable and gain > 0:
            tax += gain * self.gains_tax
        return tax
