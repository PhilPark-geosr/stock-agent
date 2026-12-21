# 한국 장후 투자 브리핑 비교 PoC

**발표 순서**　구조 변경점 → 공통 입력 자료 → 브리핑 비교

저장소 루트에서 다음 명령으로 가상 종목 1개를 두 모델에 실제로 요청해 받은 결과를 재생한다. 기본 실행에는 모델과 키가 필요 없다. HTML을 만든 뒤에는 네트워크 없이 열 수 있다.

```powershell
uv run --frozen python -m poc.briefing
Start-Process .\briefing-demo.html
```

## 구조 변경점

기준 [main f055cc0](https://github.com/PhilPark-geosr/stock-agent/commit/f055cc0265660f2570d7e532cf11a8985a6ba86e) · 기존 장후 복기 목표 [UC-C02](../design/continuous_briefing_design.md) · [도입 제안 #49](https://github.com/PhilPark-geosr/stock-agent/pull/49)

```mermaid
flowchart TB
  subgraph PROD["기존 투자 브리핑"]
    U["수동 · 예약"] --> C["BriefingCoordinator"]
    C --> A["BriefingAnalyzer"] <--> G["GeminiBriefingModel"]
    A --> H["정식 이력"] --> K["수신 설정에 따른 전달"]
  end
  subgraph POC["발표용 독립 실행"]
    D["고정된 가상 장후 자료와 prompt.md"] --> L["동일한 BriefingAnalyzer"] <--> Q["Device · PC 내부 llama.cpp"]
    D --> R["동일한 BriefingAnalyzer"] <--> M["GeminiBriefingModel"]
    L --> T["입력 해시와 종목별 결과 대조"]
    R --> T
    T --> O["로컬 HTML"]
  end
```

- [현재 생성 경로](../app/application/briefings.py)에서 쓰는 [출력 검증기](../app/application/briefing_analysis.py)와 [Gemini 출력 계약](../app/integrations/llm/gemini_briefing_model.py)을 재사용한다. 모델별로 독립 실행하며 상대 답변은 전달하지 않는다.
- 한국 장후를 가정한 고정 예제다. 실제 관심종목, 거래일 달력, 운영 DB와 예약 작업에 접근하지 않는다. 카카오 발송과 발송 대기열 등록이 없다. 당일 차트·뉴스·공시와 장전 판단은 모두 가상이다.
- 해시는 지침, 공통 출력 규칙과 자료를 대상으로 한다. 공급자별 통신 형식과 교정 문구는 다르다. 대응하는 종목과 근거 번호, 출력 형식을 검사하며 사실성은 원자료와 따로 대조한다. 오류 교정은 각 모델 최대 1회다. 한쪽 실패를 다른 모델로 대체하지 않는다.
- [실행 기록](sample.json)에서 Gemini는 계약 금액과 매출 불확실성을 들어 보류했다. Qwen은 매수를 제안했지만 이미 충족한 20만 주 조건을 다시 제시했다. 판단이 다른 이유와 다음 관찰 조건의 유용성을 따로 평가한다. 단일 가상 사례로 성능 우열을 정할 수 없다.
- 시간은 요청부터 검증까지다. 로컬 준비 시간은 파일 해시 검사, 프로세스 시작과 모델 적재를 포함한다. Gemini 시간에는 통신이 포함된다. 메모리와 장시간 운영은 측정하지 않았다.

## 두 모델 다시 실행

외부 제공이 허용된 환경에서만 `--live`를 사용한다. 이때 현재 저장소의 `prompt.md` 전체와 가상 자료가 Gemini로 나가며 사용량이 발생한다. 기본 재생은 저장된 입력 해시와 현재 입력이 다르면 중단한다. 모델·키·실행 파일은 저장소에 넣지 않는다.

1. [llama.cpp b13565](https://github.com/ggml-org/llama.cpp/releases/tag/b13565)의 llama-server와 [Qwen3 1.7B Q4_K_M](https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/tree/d7f544eead698dbd1f15126ef60b45a1e1933222)을 준비한다. 이 사례는 Windows Vulkan 빌드로 실행했다. 모델 파일 SHA-256은 코드에서 확인한다.
2. 환경 변수에 `GEMINI_API_KEY`를 설정하거나 `--env`로 개인 설정 파일을 지정한다. 기본 모델은 gemini-2.5-flash다. 아래 경로를 본인 환경에 맞춘다.

```powershell
uv run --frozen python -m poc.briefing --live --count 1 --server C:\models\llama-server.exe --model C:\models\Qwen3-1.7B-Q4_K_M.gguf --env .env --output briefing-live.html
Start-Process .\briefing-live.html
```

로컬 서버는 127.0.0.1 임시 포트에서만 실행 후 종료한다. 서버 준비에 실패하면 외부 요청 전에 멈춘다. 준비 후 개별 응답 검증 실패는 비교 미완료로 표시한다. `--count 2`는 하락 사례를, `--count 3`은 장전 기록이 없고 공시 수집이 실패한 사례를 추가한다. `--capture`로 결과를 별도 JSON에 보관할 수 있다.

```powershell
uv run --frozen python -m pytest tests/test_briefing_poc.py
```
