# 장전 판단과 장후 복기 · 한국 주식 PoC

[설계서와 구조 비교](../design/continuous_briefing_design.md) · [이전 장후 비교 실험](https://github.com/PhilPark-geosr/stock-agent/tree/da8b0707db640a90e78bd928b5883eeef017db7e/poc)

## 먼저 데모 보기

저장소 루트에서 실행한다. 키와 모델 없이 가상 종목 3개의 실제 모델 응답을 재생한다. HTML은 외부 요청 없이 열린다.

```powershell
uv run --frozen python -m poc.briefing
Start-Process .\briefing-demo.html
```

1. **구조 비교**에서 기존 운영 경로와 한국 PoC를 비교한다. 이전 PoC는 동일한 장후 자료를 두 모델에 보냈다.
2. **브리핑 데모**에서 A·B·C를 차례로 본다. 저장된 Gemini 결과는 각각 매수·매도·보류다. 이는 가상 자료로 재구성한 실험이다.
3. 왼쪽은 장전 원문이다. 오른쪽은 마감 수치, 앱이 계산한 결과와 기기 해설이다. C는 거래량 증가를 관찰했지만 실제로는 감소했다. 보류를 매도로 바꾸지 않는다.

## 두 단계를 직접 실행하기

장전 실험은 환경 변수 `GEMINI_API_KEY`가 필요하다. 기본 모델은 gemini-2.5-flash다. 장전 차트·제목 발췌와 저장소의 prompt.md를 Gemini에 전송하며 사용량이 발생한다. 응답 형식이나 근거 검증 실패 시 한 번 더 요청할 수 있다. 재실행하려면 새 기록 경로를 사용한다.

```powershell
uv run --frozen python -m poc.briefing --morning morning.json --count 3
```

장후 실험은 로컬 llama.cpp의 llama-server와 [Qwen3-1.7B GGUF](https://huggingface.co/Qwen/Qwen3-1.7B-GGUF)의 Q4_K_M 파일을 준비한다. 경로를 실제 위치로 바꾼다. 모델 SHA-256은 `briefing.py`의 MODEL_SHA와 일치해야 한다.

```powershell
uv run --frozen python -m poc.briefing --review morning.json --count 3 --server C:\llama\llama-server.exe --model C:\llama\Qwen3-1.7B-Q4_K_M.gguf --capture close.json --output close.html
uv run --frozen python -m poc.briefing --replay close.json --output replay.html
```

장후 단계는 키 없이 동작한다. 같은 날짜와 대상, 장전 근거 일치를 확인한다. 서버는 루프백에만 잠시 실행한다. 장전 판본이 없거나 종목의 마감이 미확정이면 해당 종목은 판단 불가다. 모델 시작·응답 실패 시에도 수치와 조건 대조는 남는다. 저장 결과 해시는 우발적 변경을 확인한다. 출처 인증은 제공하지 않는다.

## 실험의 한계와 검증

- `--count`는 가상 종목 1~3개다. 별도 로컬 실험은 두 단계에 동일한 `--source 파일.json`을 지정한다. 형식은 `Replay`이며 `fixture().model_dump_json(indent=2)`로 예시를 만들 수 있다. 종목별 날짜 오름차순 직전 20일, 날짜·종가·거래량, 공개 시각이 있는 제목, 당일 마감 봉과 확정 여부를 사용한다. 장전 단계에는 당일 봉 없이도 실행할 수 있다. 공개자료의 제목·출처·종목명에는 공유 가능한 정보만 넣는다.
- 장전 기준은 재구성한 08:30 KST다. 제목 공개 시각으로 선별한다. 해당 시각에 수집에 성공했는지, 누락·사후 정정이 있었는지 확인할 수 없다. 실제 장전 예측 실험이나 수익률 평가에 사용할 수 없다. 전날 브리핑 자동 인계와 실시간 공급자 검증은 포함하지 않는다.
- 기기에는 장전 의견과 이유를 보내지 않는다. 관찰 조건과 결과, 가격·거래량 방향을 바탕으로 해설을 생성하고 관련 질문을 고른다. 종목별 1회 실행한다. 해설은 표현 검사를 통과하더라도 오류가 있을 수 있다. 수치와 대조의 기준은 앱 계산이다.
- 실행 시간은 해당 실행의 관측값이다. 기기 준비 시간은 모델 검증과 로딩을 포함한다. 저장 예시는 이미 기동한 기기를 재사용했다. 운영 데이터, 실제 종목 실험 파일, 키, 모델 파일을 커밋하지 않는다. 운영 스케줄러·DB·주문·카카오를 연결하지 않는다.
- `uv run --frozen python -m pytest -q tests/test_briefing_poc.py`로 네트워크 없이 검증한다.
