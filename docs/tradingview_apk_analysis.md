# TradingView Android APK 분석 기록

분석일: 2026-10-26. 목적은 Stock Agent의 하단 탐색과 관심종목 차트 설계에 참고할 구조를 확인하는 것이다. TradingView 코드를 제품에 복사하거나 앱을 실행하지 않았다.

## 확보한 실제 APK

- 다운로드: [APKPure 공개 APK 배포 주소](https://d.apkpure.net/b/APK/com.tradingview.tradingviewapp?version=latest)
- 다운로드 당시 바이너리에서 확인한 패키지: `com.tradingview.tradingviewapp`
- 버전: `1.20.85.0.1002535`, versionCode `1002535`
- 크기: 56,292,723 bytes
- SHA-256: `f707392cbc56896dc3d2ce6785e1226aacecbfc5ea84d79cbb38bbad4ae0eae7`
- Manifest 선언: minSdk 26, targetSdk 36. `requiredSplitTypes=base__abi`이므로 단독 설치 가능한 전체 배포본이라고 주장하지 않는다.
- 로컬 보관: `C:\Users\parkp\AppData\Local\Temp\stock-agent-tradingview-analysis\tradingview.apk`. APK와 추출 코드는 Git에 포함하지 않는다.

다운로드 후보도 실제 확인했다. 당시 Uptodown 최신 다운로드 버튼은 Google Play로 연결됐고 APKMirror는 직접 요청에 Cloudflare 확인 화면을 반환했다. APKPure의 `.net` CDN에서 APK 파일을 확보했다. `latest` 주소는 변할 수 있으므로 재현 시 버전과 위 해시를 비교해야 한다.

## REA로 확인한 사실과 한계

| 분석 | 근거 | 결과 |
| --- | --- | --- |
| `open_binary` + `inspect_artifact` | inventory `ev_7fc40d26dbc09a2d3a916d928d0aca36b3d4db6c7f8f3c08a17806cbd8b62379`, inspection `ev_ab33bd104049f744d2a027e537b71e7db3b3da0a8316cc5106b4ef9eb4bfbcd8` | APK ZIP 중앙 디렉터리의 4,367개 파일을 조사했다. 실행 동작을 증명하지 않는다. |
| 선택된 리소스 파일 인벤토리 | `ev_a4272ca85d5563297b85cc984d23a47cb0bf43a1a30319cd0538bedc7733a9d6` | `fragment_main.xml`, `fragment_chart.xml`, `layout_chart_native_panel_view.xml`과 364,057-byte `assets/feature_chart_kotlin_js_client.js` 존재. `assets/chart.js`는 0 bytes이다. |
| `inspect_apk_signature` | parent `ev_56fce442a5fca0255d945391652413ee785925b91108bafa356839247cdf10e9`, summary `ev_36a45059439d04506c0e9e07b26ef2cf2b838a20b82508fcc8364056e013730a` | v2/v3 선언 인증서 SHA-256이 `44f047fc6b34b0ba0c491f825bb4e43770d2bc941220d290a70f3a8467aed601`로 일치하고 선언된 콘텐츠 digest는 현재 bytes와 일치한다. 암호학적 서명 검증과 제작자 진위 검증은 수행하지 않았다. |
| 추출한 차트 JavaScript의 `analyze_javascript_application` | parent `ev_e27dff7d84ca64332b85fbf8823bf93948ad1406f510e6fc3871885b841568cb`, summary `ev_c76a7ac89b00d86e34f00581d46a02b45710ac906e6eac403b503c42f3cb8a18` | 파일 1개, 364,057 bytes를 실행 없이 파싱했고 parse failure는 0이었다. semantic node/unknown 각 20,000개 보관 한도에 도달했으므로 의미 그래프는 부분 분석이다. |

REA의 `inspect_android_package`는 `REA_JADX_MCP_JAR` 미설정으로, `decode_android_resources`는 apktool 부재로 사용할 수 없었다. 설정을 변경하거나 JDK/JADX/apktool을 설치하지 않았다. 따라서 Java/Kotlin 메서드 디컴파일 또는 Android 런타임 분석을 완료했다고 표현하지 않는다.

전체 REA Evidence 번들은 로컬의 Git 제외 경로 `web/node_modules/.cache/tradingview-apk/rea-evidence.json`에 내보냈다. REA archive 세션은 종료했다.

## APK 내용의 직접 정적 확인

아래는 REA 인벤토리로 식별한 원본 파일을 Python 표준 라이브러리로 읽은 보조 관찰이다. REA 디컴파일 결과와 구분한다. Manifest와 layout의 Android binary XML 문자열 풀 및 시작 요소/속성을 읽었고, DEX에서는 string_ids의 문자열만 조사했다. 메서드 실행 순서나 도달 가능성을 복원한 것은 아니다.

1. `res/layout/fragment_main.xml`의 세로 레이아웃은 가중치가 있는 본문 frame과 그 아래의 `com.tradingview.tradingviewapp.core.view.custom.BottomTabView`를 갖는다. 하단 탐색과 본문을 분리한 구조가 실제 APK에서 확인된다. 개별 탭의 최종 순서·명칭과 화면 전환의 실행 결과는 이 파일만으로 확정하지 않는다.
2. `res/layout/fragment_chart.xml`에는 `WebSessionView`, `ChartPanelsLayout`, `ChartNativePanelView`가 별도 요소로 있다. `layout_chart_native_panel_view.xml`에는 버튼과 별도 RecyclerView들이 있다. 차트 영역과 조작 패널을 나누는 구조를 확인할 수 있다. 전체 차트 엔진이 로컬에 포함되거나 웹 연결 없이 작동한다는 증거는 아니다.
3. DEX 문자열에는 `ChartReelWatchlistDelegate`, `ChartWatchlistInteractorDelegate`, `ChartModule_ProvideChartActiveWatchlistInteractorFactory`, `ChartModule_ProvideChartReelWatchlistInteractorFactory`가 있다. 이는 차트와 관심목록 협력의 후보를 식별하는 근거이며 실제 호출 또는 상태 공유를 증명하지 않는다.
4. 추출한 `assets/feature_chart_kotlin_js_client.js`에는 `TradingViewApi.activeChart()`를 통해 `setSymbol`, `setResolution`, `setChartType`를 호출하고 `onIntervalChanged`를 구독하는 코드가 있다. `setActiveWatchlist` 호출과 `symbol`, `selectedInterval`, `chartType`, `layoutName`을 묶어 직렬화하는 코드도 직접 확인했다. 네이티브 조작과 차트 상태를 이어주는 브리지의 정적 근거이다. 실제 API가 실행되는 조건과 서버 응답은 확인하지 않았다.

## Stock Agent에 적용할 설계 선택

사용자가 요청한 세 항목은 **관심종목 / 차트 / AI 브리핑**이다. 다음은 관찰을 바탕으로 한 Stock Agent 고유 설계 선택이며 TradingView 원본의 완전한 동등 구현 주장이 아니다.

- 공통 하단 탐색 컴포넌트가 활성 페이지를 표시하고 본문 페이지를 교체한다.
- 사용자 관심종목과 선택 종목은 페이지 밖 공통 상태로 유지해 차트와 AI 브리핑이 같은 종목을 대상으로 한다.
- 차트 페이지는 관심종목 선택, 기간·봉 주기·표현 방식 조작, 가격/거래량 표시를 재사용 컴포넌트로 조합한다.
- 시세는 Stock Agent의 기존 시장 데이터 공급자와 인증/관심종목 권한 경계에서 제공한다. TradingView의 비공개 API나 내부 객체 구조를 가져오지 않는다.
- APK 내부의 사용자 계정·브로커·커뮤니티·주문·유료 차트 기능은 이번 사용자 요청 범위가 아니다.

## 남은 미확인 사항

- Android 실물에서의 탭 전환, 스크롤, 핀치/드래그 제스처, 상태 복원과 실제 UI 배치.
- 난독화되거나 런타임에 로드되는 전체 차트 구현과 서버 프로토콜.
- APK의 암호학적 서명 검증과 Google Play 설치본과의 바이트 단위 동일성.

기능 구현과 검증은 Stock Agent의 별도 설계·테스트 기록을 따른다.
