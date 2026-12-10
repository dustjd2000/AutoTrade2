"""창 하나짜리 UI: 현황 보기, 실행 버튼, 설정(모의투자/실투자 앱키, 사용 모드, 운용 한도).

창을 열 때는 장부와 설정 파일을 읽고, 앱키가 있으면 계좌도 조회한다(조회만, 주문 없음).
장중(평일 09:00~15:30)에는 30초마다 다시 조회한다.
주문은 버튼을 눌렀을 때 내고, 설정에서 자동 매매를 켠 모드는 평일 09:10~15:00 사이에
앱이 켜져 있으면 하루 한 번 자동으로 낸다(오늘 장부가 비어 있을 때만). 오늘 봉이 아직 없으면(늦은 개장일)
10분마다 다시 시도한다.
주문이 나간 날, 일부 체결, 오류, 15:00까지 미실행이면 설정의 보내는 Gmail 계정에서 받는 주소로 메일을 보낸다.
"""
import queue
import sqlite3
import threading
import tkinter as tk
from datetime import datetime, time, timedelta
from tkinter import messagebox, simpledialog, ttk

from autotrade2 import config, kiwoom, mailer, runner, settings
from autotrade2 import instance
from autotrade2.instance import TRADING_SUFFIX
from autotrade2.ledger import Ledger, path_for
from autotrade2.universe import ETFS

POLL_MS = 200
REFRESH_MS = 30_000  # 장중 계좌 자동 조회 주기
MARKET_OPEN = time(9, 0)
MARKET_CLOSE = time(15, 30)
AUTO_TRADE_FROM = time(9, 10)
AUTO_TRADE_UNTIL = time(15, 0)  # 마감 전에 체결될 시간을 남긴다
AUTO_RETRY = timedelta(minutes=10)  # 오늘 봉이 아직 없을 때(늦은 개장일) 다시 시도하는 간격
MODE_TEXT = {"mock": "모의투자", "live": "실투자"}
SERVER_TEXT = {"mock": "모의투자 (mockapi.kiwoom.com)", "live": "실투자 (api.kiwoom.com)"}
KEY_NOTE = {
    "mock": "모의투자용 키를 입력하세요. 실전용 키는 모의투자 서버가 거부합니다.",
    "live": "실전용 키를 입력하세요. 같은 키를 쓰는 다른 프로그램은 이 프로그램이 접속하면 연결이 끊깁니다.",
}
BUTTON_NOTE = ("계좌 새로고침: 잔고만 조회 · 매매 판단만 보기: 오늘 살 것/팔 것 계산만, 주문 없음 (결과는 로그 탭) · "
               "지금 매매 실행: 09:10 자동 매매를 지금 바로 실행")
MAIL_NOTE = ("보내는 주소에는 앱 비밀번호를 만든 Gmail 계정을 입력하세요. 받는 주소를 비우면 보내는 주소로 받습니다. "
             "보내는 주소를 비우면 메일을 보내지 않습니다.")
LIVE_CONFIRM_WORD = "실투자"
STATUS_TEXT = {"done": "완료", "partial": "부분 완료"}
RESULT_TEXT = {
    "done": "완료", "partial": "부분 완료", "unchanged": "목표 변동 없음 (주문 없음)",
    "skipped": "오늘은 이미 완료됨", "dry-run": "매매 판단 완료 (주문 없음)",
    "no-run": "오늘은 실행하지 않음 (로그 확인)",
}
ORDER_JOBS = ("trade", "order")  # 메일을 보내는 작업: 자동 매매, 주문 버튼
SIDE_TEXT = {"buy": "매수", "sell": "매도"}

# (id, 제목, 너비, 정렬)
HOLDING_COLUMNS = [
    ("code", "종목코드", 80, "center"), ("name", "종목명", 200, "w"), ("qty", "수량", 80, "e"),
    ("avg", "평단가", 100, "e"), ("price", "현재가", 100, "e"), ("value", "평가액", 120, "e"),
    ("weight", "비중", 70, "e"),
]
ORDER_COLUMNS = [
    ("day", "날짜", 100, "center"), ("time", "주문 시각", 80, "center"), ("name", "종목", 200, "w"), ("side", "구분", 60, "center"),
    ("qty", "주문수량", 80, "e"), ("price", "지정가", 100, "e"), ("filled", "체결수량", 80, "e"),
    ("fill_price", "체결단가", 100, "e"),
]


def chart_points(values, width, height, pad=20):
    """값들을 캔버스 좌표로 바꾼다. 값이 클수록 위(y가 작다)."""
    if len(values) < 2:
        return []
    low, high = min(values), max(values)
    span = (high - low) or 1.0
    step = (width - 2 * pad) / (len(values) - 1)
    return [
        (pad + i * step, height - pad - (v - low) / span * (height - 2 * pad))
        for i, v in enumerate(values)
    ]


def won(x) -> str:
    return "-" if x is None else f"{x:,.0f}"


CHART_TOP = 46  # 손익 문구 두 줄이 들어갈 차트 위쪽 여백(px)
PROFIT_COLOR = "#d1242f"  # 국내 증시 관례: 이익 빨강, 손해 파랑
LOSS_COLOR = "#1f6feb"
FLAT_COLOR = "black"


def pnl_lines(history) -> list:
    """[(날짜, 순자산), ...] → [(문구, 색), ...]. 누적(첫 기록 대비)과 전일 대비. 기록이 2일 미만이면 []."""
    if len(history) < 2:
        return []

    def change(base, now):
        diff = now - base
        text = "0원" if round(diff) == 0 else f"{diff:+,.0f}원"
        if base > 0:
            pct = diff / base * 100
            text += " (0.00%)" if round(pct, 2) == 0 else f" ({pct:+.2f}%)"
        color = PROFIT_COLOR if diff > 0 else LOSS_COLOR if diff < 0 else FLAT_COLOR
        return text, color

    (first_day, first), (last_day, last) = history[0], history[-1]
    total, total_color = change(first, last)
    daily, daily_color = change(history[-2][1], last)
    return [
        (f"누적 {total}  · {first_day} {won(first)}원 → {last_day} {won(last)}원", total_color),
        (f"전일 대비 {daily}", daily_color),
    ]


def market_hours(now: datetime) -> bool:
    return now.weekday() < 5 and MARKET_OPEN <= now.time() <= MARKET_CLOSE


def auto_trade_time(now: datetime) -> bool:
    return now.weekday() < 5 and AUTO_TRADE_FROM <= now.time() <= AUTO_TRADE_UNTIL


class App:
    def __init__(self, root, ledger_path=None, key_dir=None, settings_path=None,
                 auto_refresh=True):
        self.root = root
        self.auto = auto_refresh
        self.broker = None  # 자동 조회용 접속 객체 (토큰 재사용)
        self.job_kind = "manual"  # manual(새로고침·판단만 보기) / order(주문 버튼) / refresh(자동 조회) / trade(자동 매매)
        self.auto_tried = None  # 이 앱이 자동 매매를 시도한 날짜
        self.retry_at = None  # no-run 뒤 다시 시도할 시각
        self.auto_error = None  # (날짜, 내용) 자동 매매 오류
        self.missed_mailed = None  # "실행 안 됨" 메일을 보낸 날짜
        self.mail_thread = None  # 마지막 메일 발송 스레드
        self.ledger_override = ledger_path
        self.key_dir = key_dir
        self.settings_path = settings_path or settings.SETTINGS_PATH
        self.mode = settings.load(self.settings_path)["mode"]
        self.events = queue.Queue()
        self.busy = False
        self.curve = []
        self.history = []

        root.geometry("920x760")

        top = ttk.Frame(root, padding=8)
        top.pack(fill="x")
        self.server_var = tk.StringVar()
        self.run_var = tk.StringVar()
        self.server_label = ttk.Label(top, textvariable=self.server_var)
        self.server_label.pack(anchor="w")
        ttk.Label(top, textvariable=self.run_var).pack(anchor="w")
        self.auto_var = tk.StringVar()
        ttk.Label(top, textvariable=self.auto_var).pack(anchor="w")
        # 실투자 모드에서만 보이는 빨간 띠
        self.banner = tk.Label(top, background="#c62828", foreground="white",
                               font=("", 11, "bold"), anchor="w", padx=8, pady=4)

        bar = ttk.Frame(root, padding=(8, 0))
        bar.pack(fill="x")
        self.trade_button = ttk.Button(bar, command=self.on_trade)
        self.buttons = [
            ttk.Button(bar, text="계좌 새로고침", command=self.on_check),
            ttk.Button(bar, text="매매 판단만 보기", command=self.on_dry_run),
            self.trade_button,
        ]
        for button in self.buttons:
            button.pack(side="left", padx=(0, 6))
        ttk.Label(root, text=BUTTON_NOTE, foreground="gray").pack(anchor="w", padx=8, pady=(4, 0))

        self.tabs = tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=8, pady=8)

        status = ttk.Frame(tabs, padding=8)
        tabs.add(status, text="주식 정보")
        self.account_var = tk.StringVar(value="계좌 현황을 불러오는 중입니다. 앱키가 없으면 설정 탭에서 입력하세요.")
        ttk.Label(status, textvariable=self.account_var).pack(anchor="w", pady=(0, 6))
        self.holdings_table = self._table(status, HOLDING_COLUMNS)

        orders = ttk.Frame(tabs, padding=8)
        tabs.add(orders, text="주문 내역")
        self.orders_table = self._table(orders, ORDER_COLUMNS)

        chart = ttk.Frame(tabs, padding=8)
        tabs.add(chart, text="순자산 추이")
        self.canvas = tk.Canvas(chart, background="white", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda event: self.draw_chart())

        logs = ttk.Frame(tabs, padding=8)
        tabs.add(logs, text="로그")
        self.log_box = tk.Text(logs, state="disabled", wrap="word")
        self.log_box.pack(fill="both", expand=True)

        settings_tab = ttk.Frame(tabs, padding=8)
        tabs.add(settings_tab, text="설정")

        mode_box = ttk.LabelFrame(settings_tab, text="사용 모드", padding=8)
        mode_box.pack(fill="x")
        self.mode_var = tk.StringVar(value=self.mode)
        self.mode_radios = [
            ttk.Radiobutton(mode_box, text=MODE_TEXT[m], value=m, variable=self.mode_var,
                            command=self.on_mode)
            for m in ("mock", "live")
        ]
        for radio in self.mode_radios:
            radio.pack(side="left", padx=(0, 12))
        ttk.Label(mode_box, text="실투자로 바꾸려면 실투자 앱키와 운용 한도가 필요합니다.",
                  foreground="gray").pack(side="left")

        self.key_vars = {}
        self.auto_trade_vars = {}
        self.auto_checks = []
        saved = settings.load(self.settings_path)
        for m in ("mock", "live"):
            box = ttk.LabelFrame(settings_tab, text=MODE_TEXT[m], padding=8)
            box.pack(fill="x", pady=(8, 0))
            ttk.Label(box, text=f"서버: {SERVER_TEXT[m]}").pack(anchor="w")
            self.key_vars[m] = tk.StringVar()
            ttk.Label(box, textvariable=self.key_vars[m]).pack(anchor="w")
            ttk.Label(box, text="키 파일: " + ", ".join(kiwoom.KEY_FILES[m])).pack(anchor="w")
            self.auto_trade_vars[m] = tk.BooleanVar(value=saved[f"auto_trade_{m}"])
            check = ttk.Checkbutton(box, text="자동 매매 (평일 09:10~15:00 사이 하루 한 번)",
                                    variable=self.auto_trade_vars[m],
                                    command=lambda m=m: self.on_auto_trade(m))
            check.pack(anchor="w", pady=(4, 0))
            self.auto_checks.append(check)
            row = ttk.Frame(box)
            row.pack(fill="x", pady=(6, 0))
            ttk.Button(row, text="앱키 입력",
                       command=lambda m=m: self.on_keys(m)).pack(side="left")
            if m == "live":
                ttk.Label(row, text="   운용 한도").pack(side="left")
                self.budget_var = tk.StringVar(value=f"{self.budget():,}")
                ttk.Entry(row, textvariable=self.budget_var, width=16,
                          justify="right").pack(side="left", padx=4)
                ttk.Label(row, text="원").pack(side="left")
                ttk.Button(row, text="운용 한도 저장",
                           command=self.on_budget).pack(side="left", padx=(8, 0))
        ttk.Label(settings_tab, text=f"키 파일 위치: {self.key_dir or kiwoom.KEY_DIR}").pack(
            anchor="w", pady=(8, 0))
        mail_box = ttk.LabelFrame(settings_tab, text="메일 보고", padding=8)
        mail_box.pack(fill="x", pady=(8, 0))
        ttk.Label(mail_box, text=MAIL_NOTE, foreground="gray").pack(anchor="w")
        from_row = ttk.Frame(mail_box)
        from_row.pack(fill="x", pady=(6, 0))
        ttk.Label(from_row, text="보내는 Gmail", width=12).pack(side="left")
        self.mail_from_var = tk.StringVar(value=saved["mail_from"])
        ttk.Entry(from_row, textvariable=self.mail_from_var, width=36).pack(side="left", padx=4)
        mail_row = ttk.Frame(mail_box)
        mail_row.pack(fill="x", pady=(6, 0))
        ttk.Label(mail_row, text="받는 주소", width=12).pack(side="left")
        self.mail_var = tk.StringVar(value=saved["mail_to"])
        ttk.Entry(mail_row, textvariable=self.mail_var, width=36).pack(side="left", padx=4)
        ttk.Button(mail_row, text="주소 저장", command=self.on_mail_save).pack(side="left", padx=(8, 0))
        ttk.Button(mail_row, text="테스트 메일 보내기",
                   command=self.on_mail_test).pack(side="left", padx=(8, 0))
        pw_row = ttk.Frame(mail_box)
        pw_row.pack(fill="x", pady=(6, 0))
        ttk.Label(pw_row, text="앱 비밀번호", width=12).pack(side="left")
        self.mail_password_var = tk.StringVar()
        ttk.Entry(pw_row, textvariable=self.mail_password_var, show="*",
                  width=36).pack(side="left", padx=4)
        ttk.Button(pw_row, text="비밀번호 저장",
                   command=self.on_mail_password).pack(side="left", padx=(8, 0))
        self.mail_password_status = tk.StringVar()
        ttk.Label(pw_row, textvariable=self.mail_password_status).pack(side="left", padx=(8, 0))
        ttk.Label(mail_box, text="비밀번호 파일: " + mailer.PASSWORD_FILE,
                  foreground="gray").pack(anchor="w", pady=(4, 0))
        self.show_mail_password_status()

        _, params = config.STRATEGY
        self.strategy_text = (
            f"전략: 추세 필터 {params['n']}일 + 변동성 조절 목표 {params['target_vol'] * 100:.0f}%\n"
            f"재조정 문턱: 순자산의 {config.BAND * 100:.0f}%\n"
            f"체결 대기: 최대 {config.FILL_POLLS * config.FILL_POLL_SECONDS}초\n"
            "검증을 통과한 값이라 화면에서 바꿀 수 없습니다."
        )
        rules = ttk.LabelFrame(settings_tab, text="전략 (변경 불가)", padding=8)
        rules.pack(fill="x", pady=(8, 0))
        ttk.Label(rules, text=self.strategy_text, justify="left").pack(anchor="w")

        self.apply_mode()
        self.load_logs()
        self.refresh()
        self.root.after(POLL_MS, self._drain)
        self.refresh_account()
        self.root.after(REFRESH_MS, self._tick)

    def _tick(self) -> None:
        if not self.maybe_auto_trade() and market_hours(datetime.now()):
            self.refresh_account()
        self.maybe_mail_missed()
        self.show_auto_status()
        self.root.after(REFRESH_MS, self._tick)

    def maybe_auto_trade(self, now=None) -> bool:
        """조건이 모두 맞으면 오늘 주문을 자동으로 낸다. 하루에 한 번만 시도한다."""
        now = now or datetime.now()
        today = now.date().isoformat()
        mode = self.mode
        if (not self.auto or not settings.load(self.settings_path)[f"auto_trade_{mode}"]
                or not auto_trade_time(now) or self.busy
                or not runner.keys_present(self.key_dir, mode)
                or (mode == "live" and self.budget() <= 0) or self.auto_tried == today
                or (self.retry_at is not None and now < self.retry_at)):
            return False
        book = Ledger(self.ledger_path())
        try:
            status = book.status(today)
        finally:
            book.close()
        if status is not None:
            self.auto_tried = today
            if status == "partial":
                self.log("auto trade: today is partial, not retrying automatically "
                         "(press the order button to retry)")
            return False
        self.auto_tried = today
        self.log(f"auto trade start ({mode})")
        args = self._run_args()
        self._start(lambda log: ("status", runner.run_today(False, log, **args)),
                    kind="trade", trading=True)
        self.show_auto_status()
        return True

    def refresh_account(self) -> None:
        """계좌를 조용히 조회한다(주문 없음). 키가 없거나 다른 작업 중이면 건너뛴다."""
        if not self.auto or self.busy or not runner.keys_present(self.key_dir, self.mode):
            return
        mode, key_dir = self.mode, self.key_dir

        def job(log):
            if self.broker is None:
                self.broker = runner.connect(mode, key_dir)
            return ("snapshot", runner.check(lambda *a: None, mode=mode, key_dir=key_dir,
                                             broker=self.broker))

        self._start(job, kind="refresh")

    @staticmethod
    def _table(parent, columns):
        table = ttk.Treeview(parent, columns=[c[0] for c in columns], show="headings")
        for cid, title, width, anchor in columns:
            table.heading(cid, text=title)
            table.column(cid, width=width, anchor=anchor)
        table.pack(fill="both", expand=True)
        return table

    # ── 모드 ─────────────────────────────────────────────────

    def ledger_path(self):
        return self.ledger_override or path_for(self.mode)

    def budget(self) -> int:
        return settings.load(self.settings_path)["live_budget"]

    def apply_mode(self) -> None:
        """모드에 맞춰 창 제목, 서버 표시, 빨간 띠, 주문 버튼 이름을 바꾼다."""
        live = self.mode == "live"
        self.root.title(f"AutoTrade2 - {MODE_TEXT[self.mode]}")
        auto = settings.load(self.settings_path)[f"auto_trade_{self.mode}"]
        self.server_var.set(f"서버: {SERVER_TEXT[self.mode]}   자동 매매: {'켜짐' if auto else '꺼짐'}")
        self.trade_button.configure(text="지금 매매 실행 (실투자)" if live else "지금 매매 실행 (모의)")
        if live:
            self.banner.configure(
                text=f"실투자 모드 — 실제 돈으로 주문합니다 (운용 한도 {won(self.budget())}원)"
            )
            self.banner.pack(fill="x", pady=(0, 4), before=self.server_label)
        else:
            self.banner.pack_forget()
        self.show_auto_status()

    def auto_status_text(self, now=None) -> str:
        """오늘 자동 매매 상태 한 줄. 장부와 설정만 읽는다(서버 호출 없음)."""
        now = now or datetime.now()
        today = now.date().isoformat()
        if not settings.load(self.settings_path)[f"auto_trade_{self.mode}"]:
            return "꺼짐"
        if self.busy and self.job_kind == "trade":
            return "실행 중"
        book = Ledger(self.ledger_path())
        try:
            status = book.status(today)
            orders = [o for o in book.all_orders() if o[0] == today]
        finally:
            book.close()
        if status in ("done", "partial"):
            fills = (f" (체결 {sum(o[5] for o in orders)}/{sum(o[3] for o in orders)}주)"
                     if orders else " (주문 없음)")
            if status == "done":
                return "완료" + fills
            return "일부 체결" + fills + " — 주문 버튼으로 다시 실행"
        if self.auto_error and self.auto_error[0] == today:
            return "오류 — " + self.auto_error[1]
        if now.weekday() >= 5:
            return "주말 — 쉬는 날"
        if now.time() < AUTO_TRADE_FROM:
            return f"{AUTO_TRADE_FROM:%H:%M} 이후 시작"
        if now.time() > AUTO_TRADE_UNTIL:
            return f"오늘 시간 지남 ({AUTO_TRADE_UNTIL:%H:%M}까지만 실행)"
        if self.retry_at is not None and self.retry_at.date() == now.date():
            return f"장이 아직 열리지 않음 — {self.retry_at:%H:%M}에 다시 확인"
        if not runner.keys_present(self.key_dir, self.mode):
            return "앱키 없음"
        return "곧 시작"

    def show_auto_status(self) -> None:
        self.auto_var.set("오늘 자동 매매: " + self.auto_status_text())

    def _live_problem(self):
        if not runner.keys_present(self.key_dir, "live"):
            return "실투자 앱키를 먼저 입력하세요."
        if self.budget() <= 0:
            return "운용 한도를 먼저 저장하세요."
        return None

    def on_mode(self) -> None:
        wanted = self.mode_var.get()
        if wanted == self.mode:
            return
        if self.busy:
            messagebox.showinfo("모드 전환", "실행 중에는 모드를 바꿀 수 없습니다.")
            self.mode_var.set(self.mode)
            return
        if wanted == "live":
            problem = self._live_problem()
            if problem:
                messagebox.showerror("실투자 전환", problem)
                self.mode_var.set(self.mode)
                return
            typed = simpledialog.askstring(
                "실투자 전환",
                "실제 돈으로 주문하게 됩니다.\n"
                "같은 실전 키를 쓰는 다른 프로그램은 먼저 종료하세요.\n"
                f"전환하려면 '{LIVE_CONFIRM_WORD}'라고 입력하세요.",
                parent=self.root,
            )
            if (typed or "").strip() != LIVE_CONFIRM_WORD:
                self.mode_var.set(self.mode)
                return
        settings.save({"mode": wanted}, self.settings_path)
        self.mode = wanted
        self.apply_mode()
        self.load_logs()
        self.refresh()
        self.broker = None
        self.refresh_account()

    def on_auto_trade(self, m: str) -> None:
        var = self.auto_trade_vars[m]
        value = var.get()
        if m == "live" and value:
            typed = simpledialog.askstring(
                "실투자 자동 매매",
                "실투자 계좌에서 매일 자동으로 주문합니다.\n"
                f"켜려면 '{LIVE_CONFIRM_WORD}'라고 입력하세요.",
                parent=self.root,
            )
            if (typed or "").strip() != LIVE_CONFIRM_WORD:
                var.set(False)
                return
        settings.save({f"auto_trade_{m}": value}, self.settings_path)
        self.apply_mode()

    def on_budget(self) -> None:
        text = self.budget_var.get().replace(",", "").strip()
        if not text.isdigit():
            messagebox.showerror("운용 한도", "금액을 숫자로 입력하세요 (원 단위).")
            return
        amount = int(text)
        if self.mode == "live" and amount == 0:
            messagebox.showerror(
                "운용 한도", "실투자 모드에서는 0으로 바꿀 수 없습니다. 먼저 모의투자로 바꾸세요."
            )
            return
        settings.save({"live_budget": amount}, self.settings_path)
        self.budget_var.set(f"{amount:,}")
        self.apply_mode()

    def show_mail_password_status(self) -> None:
        has = mailer.password_present(self.key_dir)
        self.mail_password_status.set("앱 비밀번호: " + ("저장됨" if has else "없음"))

    def on_mail_save(self) -> None:
        sender = self.mail_from_var.get().strip()
        to = self.mail_var.get().strip()
        try:
            settings.save({"mail_from": sender, "mail_to": to}, self.settings_path)
        except ValueError:
            messagebox.showerror("메일 보고", "메일 주소를 확인하세요 (@가 하나 있어야 합니다).")
            return
        self.mail_from_var.set(sender)
        self.mail_var.set(to)
        messagebox.showinfo("메일 보고", "저장했습니다." if sender else "메일 보고를 껐습니다.")

    def on_mail_password(self) -> None:
        try:
            mailer.save_password(self.mail_password_var.get(), self.key_dir)
        except ValueError:
            messagebox.showerror("메일 보고", "앱 비밀번호를 입력하세요.")
            return
        self.mail_password_var.set("")
        self.show_mail_password_status()
        self.log("mail password saved")
        messagebox.showinfo("메일 보고", "저장했습니다.")

    def on_mail_test(self) -> None:
        """저장된 주소로 바로 보낸다(보내는 동안 화면이 잠깐 멈출 수 있다). 결과를 팝업으로 알린다."""
        route = self.mail_route()
        if route is None:
            messagebox.showinfo("테스트 메일", "먼저 보내는 Gmail 주소를 저장하세요.")
            return
        if not mailer.password_present(self.key_dir):
            messagebox.showinfo("테스트 메일", "먼저 앱 비밀번호를 저장하세요.")
            return
        sender, to = route
        day = datetime.now().date().isoformat()
        try:
            mailer.deliver(sender, to, f"[AutoTrade2] {day} 테스트 메일",
                           "AutoTrade2 메일 보고 설정이 동작합니다.\n", self.key_dir)
        except mailer.MailError as e:
            messagebox.showerror("테스트 메일", f"보내지 못했습니다: {e}")
            return
        except Exception as e:  # 메시지에 비밀번호가 섞일 수 있어 종류만 보인다
            messagebox.showerror("테스트 메일", f"보내지 못했습니다: {type(e).__name__}")
            return
        self.log("mail sent: test")
        messagebox.showinfo("테스트 메일", f"{to} 로 보냈습니다.")

    # ── 화면 갱신 ─────────────────────────────────────────────

    def refresh(self) -> None:
        """장부와 키 파일 유무만 읽어 화면을 다시 그린다. 서버를 호출하지 않는다."""
        for m, var in self.key_vars.items():
            has = runner.keys_present(self.key_dir, m)
            var.set(f"{MODE_TEXT[m]} 앱키: " + ("있음" if has else "없음 (앱키 입력을 눌러 저장하세요)"))
        book = Ledger(self.ledger_path())
        try:
            last = book.last_run()
            orders = book.all_orders()
            self.history = book.equity_curve()
            self.curve = [equity for _, equity in self.history]
        finally:
            book.close()

        label = f"마지막 실행 ({MODE_TEXT[self.mode]})"
        if last is None:
            self.run_var.set(f"{label}: 없음")
        else:
            day, status, equity = last
            self.run_var.set(
                f"{label}: {day} / {STATUS_TEXT.get(status, status)} / 순자산 {won(equity)}원"
            )

        self.orders_table.delete(*self.orders_table.get_children())
        for day, code, side, qty, price, filled, fill_price, ts in orders:
            self.orders_table.insert("", "end", values=(
                day, ts[11:] if ts else "-", ETFS.get(code, code), SIDE_TEXT.get(side, side),
                qty, won(price), filled, won(fill_price),
            ))
        self.draw_chart()
        self.show_auto_status()

    def draw_chart(self) -> None:
        self.canvas.delete("all")
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        points = [(x, y + CHART_TOP) for x, y in chart_points(self.curve, width, height - CHART_TOP)]
        if not points:
            self.canvas.create_text(
                width / 2, height / 2, text="실행 기록이 2일 이상 쌓이면 표시됩니다.", fill="gray"
            )
            return
        self.canvas.create_line(*[xy for point in points for xy in point], fill="#1f6feb", width=2)
        self.canvas.create_text(points[0][0], points[0][1] - 10, anchor="w",
                                text=f"{won(self.curve[0])}원")
        self.canvas.create_text(points[-1][0], points[-1][1] - 10, anchor="e",
                                text=f"{won(self.curve[-1])}원")
        for i, (text, color) in enumerate(pnl_lines(self.history)):
            self.canvas.create_text(8, 6 + i * 18, anchor="nw", text=text, fill=color)

    def show_snapshot(self, snap: dict) -> None:
        self.account_var.set(
            f"순자산 {won(snap['equity'])}원   예수금 {won(snap['deposit'])}원   "
            f"주문가능 {won(snap['orderable'])}원   ({datetime.now():%H:%M:%S} 기준)"
        )
        self.holdings_table.delete(*self.holdings_table.get_children())
        for row in snap["holdings"]:
            weight = row["value"] / snap["equity"] if snap["equity"] else 0.0
            self.holdings_table.insert("", "end", values=(
                row["code"], row["name"], row["qty"], won(row["avg_price"]),
                won(row["price"]), won(row["value"]), f"{weight * 100:.1f}%",
            ))

    def show_log(self, line: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", line + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def log(self, text: str) -> None:
        """화면에 시각과 함께 보이고, 현재 모드 장부에도 남긴다(저장 실패는 화면에만 알린다)."""
        self.show_log(f"{datetime.now():%H:%M:%S} {text}")
        try:
            book = Ledger(self.ledger_path())
            try:
                book.add_log(text)
            finally:
                book.close()
        except sqlite3.Error as e:
            self.show_log(f"log save failed: {type(e).__name__}")

    def load_logs(self) -> None:
        """로그 창을 비우고 현재 모드 장부의 오늘 로그를 불러온다."""
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")
        try:
            book = Ledger(self.ledger_path())
            try:
                rows = book.logs(datetime.now().date().isoformat())
            finally:
                book.close()
        except sqlite3.Error as e:
            self.show_log(f"log load failed: {type(e).__name__}")
            return
        for ts, text in rows:
            self.show_log(f"{ts[11:]} {text}")

    # ── 버튼 ─────────────────────────────────────────────────

    def _run_args(self) -> dict:
        """버튼을 누른 순간의 모드와 한도로 실행한다."""
        mode = self.mode
        return {
            "mode": mode,
            "budget": self.budget() if mode == "live" else None,
            "key_dir": self.key_dir,
        }

    def on_check(self) -> None:
        mode, key_dir = self.mode, self.key_dir
        self._start(lambda log: ("snapshot", runner.check(log, mode=mode, key_dir=key_dir)))

    def on_dry_run(self) -> None:
        args = self._run_args()
        self._start(lambda log: ("status", runner.run_today(True, log, **args)))

    def on_trade(self) -> None:
        args = self._run_args()
        if args["mode"] == "live":
            ok = messagebox.askyesno(
                "지금 매매 실행 (실투자)",
                f"실제 돈으로 주문합니다.\n운용 한도: {won(args['budget'])}원\n진행할까요?",
                icon="warning",
            )
        else:
            ok = messagebox.askyesno("지금 매매 실행 (모의)","모의투자 계좌에 주문을 냅니다. 진행할까요?")
        if not ok:
            return
        self._start(lambda log: ("status", runner.run_today(False, log, **args)),
                    kind="order", trading=True)

    def on_keys(self, mode: str) -> None:
        name = MODE_TEXT[mode]
        if runner.keys_present(self.key_dir, mode) and not messagebox.askyesno(
            f"{name} 앱키 입력", f"저장된 {name} 앱키를 새 값으로 바꿀까요?"
        ):
            return
        win = tk.Toplevel(self.root)
        win.title(f"{name} 앱키 입력")
        win.transient(self.root)
        win.grab_set()
        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=KEY_NOTE[mode]).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        ttk.Label(frame, text="앱키").grid(row=1, column=0, sticky="e", padx=(0, 6))
        appkey = ttk.Entry(frame, show="*", width=50)
        appkey.grid(row=1, column=1)
        ttk.Label(frame, text="시크릿키").grid(row=2, column=0, sticky="e", padx=(0, 6))
        secretkey = ttk.Entry(frame, show="*", width=50)
        secretkey.grid(row=2, column=1, pady=6)

        def save() -> None:
            try:
                runner.save_keys(appkey.get(), secretkey.get(), self.key_dir, mode)
            except ValueError:
                messagebox.showerror(f"{name} 앱키 입력", "앱키와 시크릿키를 모두 입력하세요.",
                                     parent=win)
                return
            win.destroy()
            self.refresh()

        ttk.Button(frame, text="저장", command=save).grid(row=3, column=1, sticky="e")
        appkey.focus_set()

    # ── 메일 ─────────────────────────────────────────────────

    def mail_route(self):
        """(보내는 주소, 받는 주소). 보내는 주소가 비어 있으면 None(메일 끔)."""
        saved = settings.load(self.settings_path)
        if not saved["mail_from"]:
            return None
        return saved["mail_from"], saved["mail_to"] or saved["mail_from"]

    def _send_mail(self, subject_text, body_text) -> None:
        """별도 스레드에서 보낸다. 결과는 로그 한 줄로만 남긴다. 보내는 주소가 없으면 보내지 않는다."""
        route, key_dir = self.mail_route(), self.key_dir
        if route is None:
            return
        sender, to = route

        def work() -> None:
            try:
                mailer.deliver(sender, to, subject_text, body_text, key_dir)
                self.events.put(("log", "mail sent: " + subject_text))
            except mailer.MailError as e:
                self.events.put(("log", f"mail failed: {e}"))
            except Exception as e:  # 메시지에 비밀번호가 섞일 수 있어 종류만 남긴다
                self.events.put(("log", f"mail failed: {type(e).__name__}"))

        self.mail_thread = threading.Thread(target=work, daemon=True)
        self.mail_thread.start()

    def _mail_result(self, kind, detail="") -> None:
        """주문 작업 결과 메일. done은 주문이 있었을 때만 보낸다."""
        day = datetime.now().date().isoformat()
        book = Ledger(self.ledger_path())
        try:
            orders = book.orders(day)
            last = book.last_run()
        finally:
            book.close()
        if kind == "done" and not orders:
            return
        equity = last[2] if last and last[0] == day else None
        self._send_mail(mailer.subject(self.mode, day, kind, orders, detail),
                        mailer.body(self.mode, day, kind, orders, equity, detail))

    def missed_reason(self, now) -> str:
        today = now.date().isoformat()
        if self.auto_error and self.auto_error[0] == today:
            return "오류 — " + self.auto_error[1]
        if self.retry_at is not None and self.retry_at.date() == now.date():
            return "장이 열리지 않은 것으로 보임 (휴장일?)"
        if not runner.keys_present(self.key_dir, self.mode):
            return "앱키 없음"
        return "자동 매매가 시작되지 않음"

    def maybe_mail_missed(self, now=None) -> bool:
        """평일 15:00이 지나도 오늘 장부 기록이 없으면 하루 한 번 알린다."""
        now = now or datetime.now()
        today = now.date().isoformat()
        if (self.mail_route() is None or now.weekday() >= 5 or now.time() <= AUTO_TRADE_UNTIL
                or self.missed_mailed == today
                or not settings.load(self.settings_path)[f"auto_trade_{self.mode}"]
                or (self.busy and self.job_kind in ORDER_JOBS)):
            return False
        book = Ledger(self.ledger_path())
        try:
            status = book.status(today)
        finally:
            book.close()
        if status is not None:
            return False
        self.missed_mailed = today
        reason = self.missed_reason(now)
        self._send_mail(mailer.subject(self.mode, today, "missed", detail=reason),
                        mailer.body(self.mode, today, "missed", detail=reason))
        return True

    # ── 백그라운드 작업 ──────────────────────────────────────

    def _set_controls(self, state: str) -> None:
        for widget in self.buttons + self.mode_radios + self.auto_checks:
            widget.configure(state=state)

    def _start(self, job, kind="manual", trading=False) -> None:
        """job(log)을 별도 스레드에서 돌린다. 결과는 큐로 받아 화면 스레드에서 처리한다.

        자동 조회 중에도 버튼을 잠근다. 조회와 주문이 겹치면 HTTP 429가 나기 때문이다."""
        if self.busy:
            return
        if not runner.keys_present(self.key_dir, self.mode):
            messagebox.showinfo("앱키 필요", f"{MODE_TEXT[self.mode]} 앱키를 먼저 입력하세요.")
            return
        self.job_kind = kind
        self.busy = True
        if trading:  # 주문 중에는 새로 켠 앱이 이 창을 닫지 않도록 제목으로 알린다
            self.root.title(self.root.title() + TRADING_SUFFIX)
        self._set_controls("disabled")

        def log(*parts) -> None:
            self.events.put(("log", " ".join(str(p) for p in parts)))

        def work() -> None:
            try:
                self.events.put(("result", job(log)))
            except Exception as e:  # 화면에 알리고 끝낸다
                self.events.put(("error", f"{type(e).__name__}: {e}"))

        threading.Thread(target=work, daemon=True).start()

    def _drain(self) -> None:
        while True:
            try:
                kind, payload = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self.log(payload)
                continue
            refresh = self.job_kind == "refresh"
            trade = self.job_kind == "trade"
            if kind == "error":
                if refresh:
                    self.log("auto refresh error: " + payload)
                    self.broker = None  # 다음 조회에서 토큰을 다시 받는다
                else:
                    if trade:
                        self.auto_error = (datetime.now().date().isoformat(), payload)
                    if self.job_kind in ORDER_JOBS:
                        self._mail_result("error", payload)
                    self.log("error: " + payload)
                    messagebox.showerror("오류", payload)
            else:
                what, value = payload
                if what == "snapshot":
                    self.show_snapshot(value)
                else:
                    self.log("result: " + RESULT_TEXT.get(value, str(value)))
                    if self.job_kind in ORDER_JOBS and value in ("done", "partial"):
                        self._mail_result(value)
                    if trade and value == "no-run":
                        self.auto_tried = None
                        self.retry_at = datetime.now() + AUTO_RETRY
                        self.log(f"auto trade: no bar for today yet, retrying at "
                                 f"{self.retry_at:%H:%M}")
            self.busy = False
            self._set_controls("normal")
            self.apply_mode()  # 주문 중 제목 표시를 지운다
            self.refresh()
            if not refresh:
                self.broker = None  # 버튼 작업이 새 토큰을 발급해 캐시한 토큰이 무효가 됐다
                self.refresh_account()
        self.root.after(POLL_MS, self._drain)


def main() -> None:
    if instance.close_existing() == "busy":
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning(
            "AutoTrade2", "기존 앱이 주문 중입니다. 주문이 끝난 뒤 다시 실행하세요.")
        root.destroy()
        return
    root = tk.Tk()
    App(root)
    root.mainloop()
