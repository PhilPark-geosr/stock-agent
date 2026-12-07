# Yahoo 지연 시세 모의투자 구현 계획과 검증

개인 로컬 파일럿에서 Yahoo 시세를 사용해 가상 매수·매도를 연습한다. 별도 배포 없이 `PAPER_PRICE_MODE=yahoo_delayed`로 직접 선택한다. 기본값은 `kis_realtime`이며 60초 기준을 유지한다. 모드 사이는 자동으로 전환하지 않는다.

| 추적 관계 | 사용자에게 보이는 결과 |
| --- | --- |
| UC-PT-02·03 / FR-PT-022~025 | 국내 정규장 중에 당일 정규장 가격으로 매매한다. Yahoo 모드는 가격 기준 시각부터 30분까지 허용한다. 시세를 확인하지 못하면 매매를 완료하지 않고 이유를 안내한다. |
| UC-PT-04·05 / FR-PT-022~025 | 시세의 출처와 기준 시각을 알 수 있다. 정책을 통과하지 못한 시세는 참고용이며 정상 평가나 체결에 사용하지 않는다. |
| UC-PT-06 | 체결 결과에 가격 출처, 가격 기준 시각과 앱에서 가상 체결한 시각을 제공한다. 거래 상태 미확인은 Yahoo 연습 모드에서만 허용하고 새 매매 기록에 표시한다. |

## 매수 시퀀스

```mermaid
sequenceDiagram
    actor U as 사용자
    participant UI as 브라우저
    participant S as PaperTrading
    participant B as Purchase
    participant R as FreshPriceReader
    participant Y as YahooQuoteSource
    participant P as QuotePolicy
    participant I as InvestmentPractice
    participant A as Assets
    U->>UI: 삼성전자 1주 가상 매수
    UI->>S: 매수 요청
    S->>S: 진행 연습·정규장·관심 종목 자격 확인
    S->>B: 매수 조율 요청
    B->>R: 사용 가능한 가격 요청
    R->>Y: 가격과 기준 시각 요청
    alt 시세 조회 성공
        Y-->>R: Quote
        R->>P: 가격 사용 가능 여부 확인
        P-->>R: 허용 또는 거절 이유
    else 시세 조회 실패
        Y-->>R: 조회 실패
    end
    R-->>B: Outcome[Quote]
    alt 검증 통과
        B->>I: 매수 반영 요청
        I->>A: 현금 한도 확인 및 매수 반영
        A-->>I: 적용 결과
        I-->>S: 매수 결과
        S->>S: 성공이면 자산과 체결 기록 저장
        S-->>UI: 완료 또는 실패 이유
    else 가격 실패
        B-->>S: 가격 오류
        S-->>UI: 매수 실패 이유
    end
```

## 구현 diff 발췌

```diff
-    halted: bool = False
+    halted: bool | None = False

+class MarketQuoteSource(Protocol):
+    def read(self, symbol: str) -> Quote: ...

+    if mode == 'yahoo_delayed':
+        policy = QuotePolicy(max_age=timedelta(minutes=30),
+                             require_today_regular_session=True, allow_unknown_halt=True)
+        return PaperPrices(mode, FreshPriceReader(YahooQuoteSource(), policy))

-    result = service.reader.get_price(symbol)
+    result, reference = service.reader.inspect_price(symbol)
-    reference = kis_feed.peek(symbol) if result.error else None

+    price_source: str
+    price_as_of: datetime
+    price_halted: bool | None
```

`PriceReader` 계약은 도메인에서 그대로 사용한다. 공급자 전략은 가격과 공급자가 알려 준 시각을 제공하며, `QuotePolicy`는 체결 및 평가에 사용할 수 있는 가격인지 검사한다. `FreshPriceReader`에 검증 책임을 중복 배치하지 않으며, 조회 실패 때 보이는 참고 가격도 체결 결과와 구분한다. 이전 JSON 기록에는 없는 필드를 강제하지 않는다. 의존성 파일과 DB 스키마는 변경할 필요가 없다.

## 검증 재현

- `pytest -q`와 `npm test`, `npm run build`를 실행한다. 실행 중인 미리보기의 `web/dist`에 영향을 주지 않도록 `npm run build` 실행 시 `STOCK_AGENT_WEB_BUILD_DIR`를 별도 절대 경로로 지정한다.
- 로컬 Playwright 테스트에는 `STOCK_AGENT_E2E_WEB_DIST`에 별도 빌드 디렉터리를 지정한다. 일반 회귀는 `npx playwright test`로 실행한다. 실제 Yahoo 테스트는 국내 정규장 중 `PAPER_PRICE_MODE=yahoo_delayed`를 설정하고 `npx playwright test e2e/paper-yahoo-live.spec.ts`로 실행한다. 이 경우 가격을 교체하는 테스트 API는 등록되지 않는다.
- Android 실기기는 USB 디버깅을 승인한 기기를 `adb devices -l`로 확인하고 `adb reverse tcp:8765 tcp:8765`로 로컬 테스트 서버에 연결한다. Android Chrome의 디버깅 소켓을 `adb forward tcp:9222 localabstract:chrome_devtools_remote`로 연결하고, 위 Yahoo 테스트 실행 시 `STOCK_AGENT_ANDROID_CDP=http://127.0.0.1:9222`를 지정한다. 테스트 후 두 매핑을 해제한다. 스크린샷과 체결·현금·보유 수량 근거를 로컬에 남긴다.
