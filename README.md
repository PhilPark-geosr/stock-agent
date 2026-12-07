# Stock Agent

## 모의투자 개인 파일럿

`/app/paper`에서 연습 시작·매수·매도·평가·기록·새 연습을 사용할 수 있습니다. [구현·테스트 계획 HTML](design/paper_trading_pilot_plan.html), [파일럿 정책·설계 보완](design/paper_trading_pilot_design.md)을 먼저 확인하세요.

- `.env`의 `PAPER_TRADING_ENABLED=true`, `KIS_APP_KEY`, `KIS_APP_SECRET`을 로컬에 설정하고 서버를 재시작합니다. 기본값은 비활성입니다. 키는 저장소에 커밋하지 않습니다.
- 한국투자증권의 개인 시세 이용 자격과 조건을 확인해야 합니다. 이 코드는 시세만 조회하고 실제 주문·증권 계좌 매매 API를 호출하지 않습니다.
- `cd web` 후 `npm ci`, `npm run build`로 화면과 오프라인 앱 셸을 생성합니다. 기존 FastAPI 실행 방법을 사용합니다. 기기 보관·서비스 워커는 HTTPS 또는 localhost에서 동작합니다.
- 파일럿은 수수료·세금·배당 제외, 정수 수량·이동평균 취득 원가, 국내 정규장 즉시 전량 체결입니다. 60초를 넘은 가격은 매매·평가에 사용하지 않습니다.
- 새 연습의 종료 평가에 실패하면 기존 연습을 유지합니다. 장외·오래된 시세 때문에 보유분이 있는 연습의 종료가 제한될 수 있습니다.
- `pytest -q`, `cd web && npm test`로 회귀를 검증합니다. 브라우저 테스트는 `npm run test:e2e`입니다. 설치된 Chrome을 사용하려면 `PLAYWRIGHT_CHANNEL=chrome`, Python 실행 경로를 지정하려면 `E2E_PYTHON`을 설정합니다. 녹화에는 `npx playwright install ffmpeg`가 필요합니다.
- 브라우저 테스트는 격리된 DB와 테스트 가격을 사용합니다. 영상은 `artifacts/paper-trading/browser/`에 저장하며 실제 Android 녹화와 구분합니다. `python tools/paper_report.py`로 HTML 계획서·영상 보고서를 생성합니다.

## React 웹: 초대 등록과 공통 분석·알림 화면

새 웹 화면은 **React·TypeScript·Vite**로 구성됩니다. 카카오 로그인, 운영자 초대 발급, 초대 등록과 베타 이용 권한 확인, 관심종목 관리·검색, 저장된 최신 공통 분석과 이력·상세 조회, 수동 분석, 사용자 알림 조건 관리, 카카오 알림 연결·해제를 제공합니다. 기존 Electron은 유지되며 일반 서비스 API에는 동일한 베타 권한 검사가 적용됩니다. 개인 API 키와 Capacitor Android 패키징은 이번 범위에서 제외합니다. 기능별 수용 기준은 [Electron 사용자 기능의 웹 이전 요구사항](design/web_electron_feature_parity_requirements.md)에 있습니다.

### 로컬에서 빌드된 웹 실행

기존 Python 설치와 카카오 설정을 마친 뒤, `.env`에 다음 값을 설정합니다. 기존 로더는 프로세스 환경보다 프로젝트 `.env`를 우선하므로 설정을 바꿀 때 이 파일을 수정하고 서버를 재시작하세요.

```env
ADMIN_ACCOUNT_ID=
WEB_ORIGIN=http://127.0.0.1:8000
WEB_COOKIE_SECURE=false
SCHEDULER_ENABLED=false
KAKAO_REDIRECT_URI=http://127.0.0.1:8000/auth/kakao/callback
```

`WEB_COOKIE_SECURE=false`는 로컬 HTTP 전용입니다. HTTPS 운영 환경에서는 `true`를 사용하고 `WEB_ORIGIN`과 카카오 Redirect URI를 실제 주소에 맞춰 설정합니다. 초대·로그인 확인만 할 때는 스케줄러를 끄면 정기 AI 호출이 실행되지 않습니다.

프로젝트 루트에서 실행합니다.

```powershell
npm --prefix web ci
npm --prefix web run build
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

브라우저에서 `http://127.0.0.1:8000/login`에 접속합니다. 카카오 콘솔에도 위 콜백 주소를 등록해야 합니다. 기존 `/` 화면과 API는 그대로 유지합니다. 웹을 빌드하지 않았다면 `/login`은 503을 반환합니다.

### Tailscale Serve로 모바일 웹 로그인 시험

#### PC·Android 연결과 HTTPS 설정

1. [Tailscale 다운로드](https://tailscale.com/download)에서 Windows용 앱을 설치하고 로그인합니다. Android 폰에도 Tailscale 앱을 설치하고 같은 계정으로 로그인합니다.
2. 두 기기에서 Tailscale 연결을 켭니다. Android에서는 VPN 연결 요청을 허용합니다. [관리 콘솔의 기기 목록](https://login.tailscale.com/admin/machines)에서 PC와 폰이 같은 개인 네트워크(tailnet)에 연결되었는지 확인합니다.
3. [관리 콘솔의 DNS 설정](https://login.tailscale.com/admin/dns)에서 **MagicDNS**를 켜고, **HTTPS Certificates → Enable HTTPS**를 활성화합니다. 인증서 발급 시 기기 도메인이 공개 인증서 기록에 남는다는 안내를 확인합니다. 이 시험에는 일반 인터넷 공개 기능인 Funnel을 사용하지 않습니다.
4. 앞의 웹 빌드·실행 절차대로 PC의 Python 서버를 실행합니다. PC 브라우저에서 `http://127.0.0.1:8000/health`를 열어 `{"status":"ok"}`를 확인합니다. 서버는 `127.0.0.1:8000`으로 실행한 상태를 유지합니다.
5. 별도 PowerShell에서 다음을 실행합니다. HTTPS 활성화 안내 URL이 나오면 해당 링크에서 설정을 완료한 뒤 다시 실행합니다.

   ```powershell
   tailscale status
   tailscale serve --bg http://127.0.0.1:8000
   tailscale serve status
   ```

   `tailscale` 명령을 찾지 못하면 설치 후 PowerShell을 다시 열거나 기본 설치 경로의 실행 파일을 사용합니다. 예: `& 'C:\Program Files\Tailscale\tailscale.exe' serve --bg http://127.0.0.1:8000`.

6. Serve가 출력한 `https://기기이름.tailXXXXXX.ts.net` 주소를 확인합니다. 아래의 `pc-name.tailXXXXXX.ts.net`은 이 실제 도메인으로 바꿉니다. 폰에서 Wi-Fi를 끄고 모바일 데이터를 켠 뒤, Tailscale 연결을 유지한 상태로 해당 주소의 `/health`를 열어 같은 응답을 확인합니다.

`--bg`는 Serve를 백그라운드에서 유지하지만 Python 서버를 대신 실행하지는 않습니다. PC가 켜져 있고 Python 서버와 양쪽 Tailscale 연결이 유지되어야 새 요청을 처리할 수 있습니다. 이 안내의 기본 HTTPS Serve만 중지하려면 `tailscale serve --https=443 off`를 실행합니다.

접속되지 않으면 PC 로컬 `/health` → 두 기기의 Tailscale 연결 → `tailscale serve status`의 대상 주소 → MagicDNS·HTTPS 설정 순서로 확인합니다. tailnet 접근 정책을 별도로 제한했다면 폰에서 PC의 HTTPS 포트(443) 접근을 허용하는지도 확인합니다.

설정 근거: [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve), [Serve 명령](https://tailscale.com/docs/reference/tailscale-cli/serve), [HTTPS 활성화](https://tailscale.com/docs/how-to/set-up-https-certificates).

#### 카카오 로그인 설정과 확인

프로젝트 `.env`의 로그인 설정을 모바일에서 접속할 HTTPS 주소에 맞춥니다.

```env
WEB_ORIGIN=https://pc-name.tailXXXXXX.ts.net
KAKAO_REDIRECT_URI=https://pc-name.tailXXXXXX.ts.net/auth/kakao/callback
WEB_COOKIE_SECURE=true
```

1. `WEB_ORIGIN`에는 `/login` 같은 경로 없이 HTTPS 출처만 지정합니다. 현재 서버는 하나의 웹 출처를 허용하므로, 이 설정에서는 PC에서도 같은 Serve 주소로 웹을 이용합니다.
2. 카카오 Developers의 REST API 키 설정에 위 `KAKAO_REDIRECT_URI`와 정확히 같은 로그인 Redirect URI를 추가합니다.
3. Python 서버를 재시작하고 폰에서 `https://pc-name.tailXXXXXX.ts.net/login`에 접속해 로그인합니다. `.env` 변경만으로 Tailscale Serve를 재시작할 필요는 없습니다.

로그인 중 `403`이 발생하면 응답의 `detail`을 확인합니다. `Untrusted web origin`이면 브라우저 접속 출처와 `WEB_ORIGIN`이 다른 것입니다. Origin 검사를 해제하지 말고 실제 접속 주소와 설정을 맞춥니다. 카카오 화면에 `KOE006`이 표시되면 [공식 에러 안내](https://developers.kakao.com/docs/ko/kakaologin/trouble-shooting)에 따라 등록된 Redirect URI와 요청 주소를 확인합니다.

모바일에서 콜백을 `127.0.0.1`로 두면 PC가 아니라 폰 자신으로 돌아가므로 Serve 주소가 필요합니다. 카카오 알림 연결까지 시험할 때는 `KAKAO_NOTIFICATION_REDIRECT_URI`도 `https://pc-name.tailXXXXXX.ts.net/notification-connections/kakao/callback`으로 설정하고 카카오 콘솔에 별도로 등록합니다.

검증은 모바일 데이터에서 `/health` 도달 확인 → 서비스 로그인 완료 → 저장된 분석 결과 조회 순서로 진행합니다. `/health` 성공만으로 로그인이나 오프라인 보관이 검증되지는 않습니다. 개인 PC·모바일 이용의 합의 사항과 미결정 사항은 [요구사항 문서](design/personal_pc_mobile_requirements.md)를 참고하세요.

#### 테스트 알림 보내기

메시지의 **자세히 보기**는 PC·모바일 모두 `.env`의 `WEB_ORIGIN`에 `/app`을 붙인 주소로 이동합니다. 카카오 Developers의 **앱 → 제품 링크 관리 → 웹 도메인**에도 `WEB_ORIGIN`과 같은 도메인을 등록하세요. 메시지용 웹 도메인 등록은 로그인 Redirect URI 등록과 별도입니다. 설정·코드 변경 후 Python 서버를 재시작하고 새 메시지로 확인합니다. 이미 받은 메시지의 링크는 바뀌지 않습니다. 메시지를 열 때도 폰의 Tailscale 연결과 PC 서버 실행이 필요합니다. [공식 링크 설정 안내](https://developers.kakao.com/docs/ko/message-template/default#link).

카카오 알림 연결 후에는 `/app`의 **카카오 알림 연결** 영역 안에 있는 **테스트 알림 보내기**로 본인의 카카오톡 나와의 채팅에 고정 메시지 한 건을 보낼 수 있습니다. AI 분석이나 조건 평가는 실행하지 않습니다. 성공 표시는 카카오의 발송 접수를 뜻하므로 실제 수신은 카카오톡에서 확인하세요. 전송 결과를 확인하지 못했다면 수신함을 먼저 확인한 뒤 다시 시도하세요. 자동 재시도는 하지 않습니다. 설계와 검증 범위는 [테스트 알림 설계](design/notification_test_design.md)에 있습니다.

### 첫 운영자 지정과 발급

1. `/login`에서 카카오 로그인합니다. 팝업이 차단되면 허용한 뒤 다시 시도합니다.
2. 표시된 **내 서비스 계정 ID**를 확인합니다.
3. `.env`의 `ADMIN_ACCOUNT_ID`에 그 ID 하나를 설정하고 서버를 재시작합니다.
4. `/admin`에 접속해 초대 코드를 발급하고 복사합니다. 기존 유효 세션을 그대로 사용할 수 있습니다.
5. 코드를 전달할 사용자에게 웹 로그인 주소와 함께 직접 보냅니다. 사용자는 로그인 후 `/invite`에서 코드를 등록하면 `/app` 메인 화면으로 이동합니다.

첫 로그인 계정을 자동으로 운영자로 지정하지 않습니다. 운영자 설정이 비어 있으면 아무도 발급할 수 없습니다. 운영자는 베타 권한 없이 발급 가능하며, 발급으로 베타 권한을 얻지는 않습니다.

한 요청에 코드 하나를 발급합니다. 정확히 발급 후 7일이 되는 시점부터 만료되며 화면은 한국 시간으로 기한을 표시합니다. 원문은 발급 응답에서만 제공하고 DB에는 해시만 저장하므로 새로고침 후 다시 조회할 수 없습니다. 요청 중 중복 클릭과 자동 재시도는 하지 않습니다. 응답을 받지 못한 경우 서버에는 발급 기록이 남아 있을 수 있습니다.

### 초대 등록과 서비스 이용

1. `/login`에서 카카오 로그인합니다. 베타 권한이 없으면 `/invite`로 안내됩니다.
2. 초대 코드를 등록합니다. 미발급·사용됨·만료된 코드는 사용할 수 없으며, 같은 코드를 동시에 등록해도 한 계정만 권한을 얻습니다.
3. 등록 후 `/app`에서 관심종목을 관리하고 저장된 최신 공통 분석과 이력·상세 결과를 조회합니다. 분석 결과가 없으면 빈 상태로 표시하며, 조회만으로 새 유료 분석을 실행하지 않습니다. **수동 분석 실행**을 누르면 새 공통 결과를 저장합니다.
4. 알림 조건을 등록·삭제하고 카카오 알림 연결 상태를 확인·연결·해제할 수 있습니다. 모바일의 카카오 추가 동의는 같은 탭에서 진행하고 웹 화면으로 돌아옵니다. 알림 조건은 예약 분석 후 사용자별로 평가되며, 수동 분석 자체가 알림을 발송하지는 않습니다.
5. 다음 로그인부터는 코드를 다시 등록하지 않고 메인 화면으로 들어갑니다. 코드의 등록 기한이 지나도 이미 얻은 권한은 유지됩니다.

기존 계정의 데이터는 보존하지만 베타 권한은 자동으로 부여하지 않습니다. 운영자도 일반 서비스를 이용하려면 코드를 등록해야 합니다. 로컬에서 운영자가 직접 확인할 때는 `/admin`에서 발급한 코드를 본인의 `/invite` 화면에 등록하면 됩니다. 스케줄러를 끈 환경에서는 새로운 정기 분석 결과가 쌓이지 않습니다.

### 웹 개발과 검증

Vite 개발 시에는 `.env`의 `WEB_ORIGIN=http://127.0.0.1:5173`으로 바꾸고 FastAPI를 재시작합니다. 카카오 콜백은 계속 8000번 서버를 사용합니다. 별도 터미널에서 `npm --prefix web run dev` 실행 후 `http://127.0.0.1:5173/login`을 엽니다. 개발 서버의 화면 접근과 무관하게 실제 발급 API는 FastAPI에서 권한을 검사합니다.

```powershell
uv run pytest
npm --prefix desktop-demo test
npm --prefix desktop-demo run check
npm --prefix web test
npm --prefix web run typecheck
npm --prefix web run build
# 최초 한 번 web 폴더에서: npx playwright install chromium
npm --prefix web run test:e2e
```

브라우저 테스트는 임시 DB와 테스트 전용 카카오 대역을 사용합니다. 실제 DB, 사용자 키, 외부 AI 호출을 사용하지 않으며 제품에 로그인 우회 경로를 추가하지 않습니다. 로그인 토큰은 HttpOnly 쿠키에만 전달하고 변경 요청의 Origin을 검사합니다. 실제 카카오 서비스 연결은 본인의 앱 설정으로 별도 확인해야 합니다.

## 기존 Electron 서비스

카카오 서비스 로그인과 사용자별 관심 종목 구독을 제공하는 Electron 기반 주식 분석 앱입니다. FastAPI 백엔드는 `yfinance` 시장 데이터와 Gemini를 이용해 종목별 공유 분석을 생성하고 SQLite에 보관합니다.

## 요구사항

- Python 3.11 이상과 [uv](https://docs.astral.sh/uv/)
- Node.js 22.12 이상과 npm 10 이상
- Gemini API 키
- 카카오 Developers 애플리케이션의 REST API 키

## 카카오 Developers 설정

카카오 Developers에서 애플리케이션을 선택한 뒤 다음을 설정합니다.

1. **카카오 로그인**을 활성화합니다.
2. REST API 키의 **카카오 로그인 Redirect URI**에 로그인과 알림 연결용 주소를 모두 정확히 등록합니다.

   ```text
   http://127.0.0.1:8000/auth/kakao/callback
   http://127.0.0.1:8000/notification-connections/kakao/callback
   ```

3. REST API 키를 복사합니다.
4. 클라이언트 시크릿을 활성화한 경우에만 해당 값을 함께 복사합니다.

서비스 로그인은 카카오 회원번호만 확인하고 `talk_message`를 요청하지 않습니다. 로그인 뒤 사용자가 별도로 **카카오 알림 연결**을 선택할 때만 `talk_message` 추가 동의를 요청합니다. `localhost`와 `127.0.0.1`, 포트, 경로 및 마지막 슬래시는 서로 다른 Redirect URI로 취급되므로 `.env`와 카카오 콘솔의 값을 완전히 일치시켜야 합니다.

## 설치 및 환경변수

```powershell
uv sync
Copy-Item .env.example .env
```

`.env`에서 다음 값을 설정합니다.

```env
GEMINI_API_KEY=your-gemini-api-key
GEMINI_MODEL=gemini-2.5-flash
DATABASE_URL=sqlite:///./stock_agent.db

KAKAO_REST_API_KEY=your-kakao-rest-api-key
KAKAO_REDIRECT_URI=http://127.0.0.1:8000/auth/kakao/callback
KAKAO_NOTIFICATION_REDIRECT_URI=http://127.0.0.1:8000/notification-connections/kakao/callback
KAKAO_CLIENT_SECRET=
NOTIFICATION_TOKEN_FERNET_KEY=generated-fernet-key
```

- `KAKAO_REST_API_KEY`는 필수입니다.
- `KAKAO_CLIENT_SECRET`은 카카오 콘솔에서 시크릿을 활성화했을 때만 입력합니다.
- `KAKAO_NOTIFICATION_REDIRECT_URI`는 카카오 콘솔에 별도로 등록한 알림 연결 callback과 정확히 같아야 합니다.
- `NOTIFICATION_TOKEN_FERNET_KEY`는 카카오 알림 access/refresh token 암호화에 필수입니다. 누락되면 로그인과 분석은 계속 동작하지만 알림 연결 API만 503을 반환합니다.
- `KAKAO_ACCESS_TOKEN`, `KAKAO_REFRESH_TOKEN`은 서비스 로그인 설정이 아닙니다. 로그인 과정에서 받은 카카오 토큰은 회원번호 확인 후 저장하지 않습니다.
- 서버 시작 시 Alembic 마이그레이션이 자동으로 최신 리비전까지 적용됩니다.

Fernet 키는 한 번 생성해 안전하게 보관하고, 이미 저장된 토큰이 있는 상태에서 임의로 교체하지 않습니다.

```powershell
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## 실행

### Electron 앱

```powershell
Set-Location desktop-demo
npm ci
npm start
```

기본 설정에서는 Electron이 `http://127.0.0.1:8000/health`를 확인합니다. 서버가 없으면 프로젝트 루트의 `.venv` 또는 `.python311`을 이용해 FastAPI를 자동 실행합니다. 백엔드를 직접 실행하려면 다음 명령을 먼저 실행해도 됩니다.

```powershell
uv run uvicorn app.main:app --reload
```

별도 중앙 서버를 사용할 때는 Electron을 시작하기 전에 `STOCK_AGENT_API_URL`을 설정합니다.

```powershell
$env:STOCK_AGENT_API_URL = "https://stock-agent.example.com"
npm start
```

## 로그인 흐름과 세션

1. 앱 시작 시 Electron main process가 저장된 서비스 세션을 복원합니다.
2. 유효한 세션이 없으면 로그인 화면을 표시합니다.
3. **카카오로 로그인**을 누르면 앱이 5분짜리 로그인 시도를 만들고 기본 브라우저에서 카카오 로그인을 엽니다.
4. 카카오가 FastAPI 콜백으로 인가 코드를 전달하면 서버가 `/v2/user/me`의 회원번호를 `LoginIdentity`로 변환해 계정을 조회하거나 생성합니다.
5. Electron은 완료된 로그인 시도를 한 번만 교환해 Stock Agent 자체 세션을 받고 분석 화면으로 전환합니다.

서비스 세션은 30일 절대 만료이며, 서버에는 원문이 아니라 SHA-256 해시만 저장됩니다. 원문 세션 토큰은 renderer나 `localStorage`에 노출하지 않고 Electron main process에서만 사용합니다. 저장 시 OS 암호화 기능인 Electron `safeStorage`를 사용하며, 암호화를 사용할 수 없는 환경에서는 디스크에 평문으로 기록하지 않고 현재 실행의 메모리에만 유지합니다. 401 응답이나 로그아웃 시 로컬 토큰을 제거합니다.

## 현재 1차 구현 범위

- 관심 종목 구독과 자연어 알림 조건은 로그인한 사용자 계정별로 격리됩니다.
- 같은 종목의 분석은 사용자별로 복제하지 않고 공용으로 생성합니다.
- 사용자는 자신이 활성 구독한 종목의 안전한 공유 분석만 조회하거나 수동 실행할 수 있습니다.
- 공유 분석에는 시스템 시장 조건만 사용하며 사용자 알림 조건은 저장·조회·종료까지만 제공합니다.
- 스케줄 분석에서 시스템 신호가 발생하면 활성 구독자 중 카카오 알림을 연결한 사용자에게 기본 알림 한 건을 발송하고 사용자별 성공·실패 이력을 기록합니다.
- 사용자별 조건 평가는 후속 설계 범위입니다.

서비스 로그인 자체에는 `talk_message` 권한이나 메시지 토큰이 필요하지 않으며, 알림 연결은 로그인과 별도의 동의·생명주기를 가집니다.

## 주요 API

인증 API를 제외한 사용자 데이터 및 분석 API는 `Authorization: Bearer <service-session-token>`을 요구합니다.

- `POST /auth/login-attempts` — 브라우저 로그인 시도 생성
- `POST /auth/login-attempts/{attempt_id}/exchange` — 완료된 로그인 시도를 서비스 세션으로 교환
- `GET /auth/session`, `DELETE /auth/session` — 현재 세션 확인 및 로그아웃
- `GET /auth/kakao/callback` — 카카오 인가 콜백
- `POST /notification-connections/kakao/authorize` — 카카오 알림 추가 동의 시작
- `GET`, `DELETE /notification-connections/kakao` — 현재 사용자의 알림 연결 조회·해제
- `GET /notification-connections/kakao/callback` — 카카오 알림 연결 콜백
- `GET`, `POST`, `DELETE /watchlist` — 현재 사용자 관심 종목 구독 관리
- `GET`, `POST`, `DELETE /alert-conditions` — 현재 사용자 알림 조건 관리
- `GET /stocks/{symbol}/analysis`, `GET /stocks/{symbol}/analysis/latest` — 구독 종목의 공유 분석 조회
- `POST /stocks/{symbol}/analysis` — 구독 종목의 공유 분석 수동 실행

## 테스트

```powershell
uv run pytest
Set-Location desktop-demo
npm run check
npm test
```

카카오 HTTP 요청은 자동 테스트에서 대역으로 검증합니다. 실제 카카오 로그인 스모크 테스트에는 카카오 Developers 설정과 유효한 키가 필요합니다.

## 연속 투자 브리핑

최근 n거래일 차트, 뉴스·공식 공시, 직전 브리핑을 연결하는 장전·장후 브리핑과 사용자별 카카오 전달을 제공합니다. `prompt.md`는 운영 CLI로 미리보기·적용·롤백할 수 있습니다.

[실행 방법·설정·지원 범위·검증 기록](docs/continuous_briefing_implementation.md)을 참고하세요.

## 종목 검색과 기준정보 갱신

관심종목 등록·알림 대상 선택·저장 브리핑 검색에서 공통 검색과 정렬을 사용합니다. 기준정보 갱신은 독립 기능이며 자동 실행은 기본 비활성입니다. 공급자 키와 운영 정책 확인이 필요합니다.

[API 요청 예제·DB 이관·공급자 제약·남은 정책](docs/stock_search_operations.md)을 먼저 확인하세요.
### 차트와 모의투자 화면 연결

`/app?section=chart&symbol=005930.KS`에서 본인의 관심 종목 차트를 확인할 수 있습니다. 네 메뉴 공통 탐색으로 관심종목·차트·AI 브리핑·모의투자를 이동하며, 차트의 가상 매수·매도 버튼은 같은 종목의 입력 화면을 엽니다. yfinance 차트의 지연 종가는 가상 체결에 사용하지 않습니다. 매매 시세·자격은 기존 모의투자 API에서 다시 확인합니다. 설계 및 검증 범위: [차트 통합](design/paper_trading_chart_integration.md).
