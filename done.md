# Yahoo 지연 시세 모의투자 완료 체크리스트

검증일은 2026-12-07(KST)이다. 작업 브랜치는 `codex/paper-trading-design`이다.

- [ ] 모든 기능을 구현했고 테스트를 통과했으며 테스트 코드를 남겼는가?
  - 구현, 서버 회귀 238개, 화면 단위 46개, 브라우저 회귀 9개, TypeScript·Vite 빌드가 통과했다. `tests/test_yahoo_paper_prices.py`와 `web/e2e/paper-yahoo-live.spec.ts`를 남겼다. 실행 명령은 각각 `python -m pytest -q`, `npm test`, `npx playwright test`, `npm run build`였다.
  - `PAPER_PRICE_MODE=yahoo_delayed`로 실행한 실제 Yahoo 시세 PC Chrome 테스트 1개가 통과했다. 격리 DB에서 삼성전자 1주를 185,800원에 가상 매수했다. 가격 기준 시각은 10:30:11, 가상 체결 시각은 10:50:18.113963이었다. 현금은 2,000,000원에서 1,814,200원으로 줄었고 새로고침 후 1주와 기록을 확인했다.
  - PC Chrome 재검증도 통과했다. 11:04:06 KST에 삼성전자 1주를 187,700원에 가상 매수했다. 시세 기준은 10:44:03 KST였고, 체결 후 현금 1,812,300원과 새로고침 후 보유 1주를 확인했다. Playwright 결과에 execution-evidence.json, yahoo-buy-complete.png, yahoo-buy-record.png를 남겼다.
  - Android 실기기는 미완료다. Google 공식 ADB 37.0.3을 설치했으나 `adb devices -l` 결과에 기기가 없었다. PC Chrome의 모바일 뷰포트 결과를 실기기 결과로 간주하지 않는다.
- [x] 계획에 명시한 의존성과 규약 이외의 항목을 추가하지 않았는가?
  - 기존 `yfinance`, `exchange-calendars`, pytest, Playwright를 재사용했다. 이번 작업에서 Python/npm 매니페스트나 잠금 파일에 패키지를 추가하지 않았다. 현재 Git에 보이는 관련 매니페스트 차이는 앞서 작업한 `websockets`, `lightweight-charts` 변경이다. ADB는 계획에 명시한 외부 검증 도구이며 앱 의존성이 아니다. 체결 기록은 기존 JSON 필드에 저장해 DB 마이그레이션을 추가하지 않았다.
- [x] 모호한 부분을 해소했는가? 남았다면 사용자에게 알렸는가?
  - Yahoo는 30분, 당일 정규장 시세, 주문 시점 국내 정규장, 확인된 거래 중단 차단 및 미확인 표시 후 허용을 적용했다. KIS는 60초를 유지한다. 실기기 검증에 필요한 USB 연결이 아직 감지되지 않았고, 사용자에게 케이블 연결과 디버깅 허용을 안내했다.

검증용 서버는 로컬 루프백과 별도 DB에서 실행했다. 초기 빌드가 기존 확인용 화면 디렉터리를 잠시 덮어썼다. 이전 빌드와 동일한 해시로 화면 파일을 복원하고, Tailscale 주소가 원래 번들 `index-BND9auER.js`를 제공하는 것을 확인했다. 이후 빌드는 `STOCK_AGENT_WEB_BUILD_DIR`로 격리했다. 기존 서버의 프로세스, 데이터베이스, Tailscale 설정에는 변경을 가하지 않았다.
