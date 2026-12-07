"""Build portable HTML plan and evidence report; hardware videos are out of scope."""
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import subprocess
import shutil

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / 'artifacts/paper-trading/browser'
STYLE = '''*{box-sizing:border-box}body{font:15px/1.65 "Segoe UI","Malgun Gothic",sans-serif;background:#f2f4f7;color:#172234;margin:0}main{max-width:1160px;margin:auto;padding:36px 24px}h1{font-size:30px;letter-spacing:-1px}h2{font-size:21px;margin-top:38px}p{max-width:920px}nav{display:flex;gap:16px;flex-wrap:wrap}a{color:#174ac4}.table-scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;background:#fff;margin:18px 0}th,td{text-align:left;vertical-align:top;padding:14px 16px;border-bottom:1px solid #dbe1e9}th{background:#e6ebf3;white-space:nowrap}td{min-width:110px}small{color:#596477}.pass{color:#087353}.pending{color:#94600c}.note{padding:16px;border-left:4px solid #2962ff;background:#fff}video{width:100%;max-width:420px;max-height:720px;background:#111}img{max-width:100%;height:auto}button,select{font:inherit;padding:8px 12px;border-radius:6px;border:1px solid #aeb8c8;background:#fff}figure{margin:20px 0}figcaption{color:#596477}code{overflow-wrap:anywhere}@media(max-width:600px){main{padding:20px 14px}h1{font-size:25px}td,th{padding:10px}.table-scroll{max-width:100%}}'''


def table(headers, rows):
    return '<div class="table-scroll"><table><thead><tr>' + ''.join('<th>'+escape(h)+'</th>' for h in headers) + '</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(cell)+'</td>' for cell in row)+'</tr>' for row in rows)+'</tbody></table></div>'


def document(title, content):
    return '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+title+'</title><style>'+STYLE+'</style><main><h1>'+title+'</h1>'+content+'</main></html>'


def main():
    stages = [
        ('매수 파일럿','Purchase → PriceReader → InvestmentPractice → Assets','정상·현금 부족·가격 실패'),
        ('연습 시작','초기 자금·사용자별 진행 연습 하나','입력·중복 시작·불변 초기 금액'),
        ('대상·권한','본인 연습·베타 권한·현재 관심 국내 주식','타인·미국·관심 해제 거부'),
        ('포트폴리오','현금·수량·원가·평가·기준 시각','일부/전체 실패·무보유·합계'),
        ('매도','추가 매수·부분/전량 매도·이동평균 원가','잔여 원가·실현손익·수량 부족'),
        ('이유·기록','선택적 이유와 완료 사실 보존','현황·기록 일치·실패 제외'),
        ('연습 종료','평가 결과 보존 후 새 연습','종료 실패 롤백·고정 결과'),
        ('일관성','원자적 저장·버전·요청 영수증','동시 요청·중복·재시작·응답 유실'),
        ('실제 시세','KIS KRX 스트림 어댑터·최신성','파서·60초 경계 통과 / 실제 키 연결 미검증'),
        ('모바일 연결','반응형·IndexedDB·앱 셸·재연결','브라우저 모바일 화면 통과 / 실제 폰 미검증'),
    ]
    policies = [
        ('플랫폼','React·FastAPI·기존 로그인 재사용, Android 브라우저 대상'),
        ('계산','비용·세금·배당 제외, 정수 수량, Decimal·이동평균 원가'),
        ('체결','정규장 최신 가격 즉시 전량, 가격 변경 재확인 없음, 실제 주문 없음'),
        ('가격','기준 시각 60초 이내, 조회 화면 10초 갱신, 숨긴 화면 중단'),
        ('종료','가격 전부 확보 시에만 종료·새 시작, 자동 청산·종료 후 재평가 없음'),
        ('오프라인','받은 현황·기록 읽기 전용, 계정 분리·로그아웃 삭제, 자동 매매 재전송 없음'),
        ('영상','사용자 변경 요청: 브라우저 검증 영상만 녹화. 실제 폰 녹화 제외'),
    ]
    tests = [
        ('단위·API·DB','계산 기준 사례·부족·타인·관심 해제·중복·롤백·동시 매도','pytest tests/test_paper_trading.py'),
        ('전체 회귀','기존 기능·기존 DB 마이그레이션 데이터 유지','pytest -q / npm test'),
        ('실제 브라우저','자금→매수→추가 매수→부분 매도→기록→응답 유실→오프라인 재시작→종료','Playwright + 실제 서버·테스트 DB'),
        ('화면 확인','320·390·412·1024px, 다크·라이트, PNG 직접 검토','스크린샷·콘솔 오류·가로 넘침'),
        ('외부 의존','실제 KIS 키·장중 가격, Android 외부 접속','미검증을 통과로 처리하지 않음'),
    ]
    plan = '<p class="note">UX 기준안 v1에 기반한 통합 파일럿. 원본 차트 브랜치는 수정하지 않습니다. 구현과 자동 검증은 진행했으며 실제 시세·기기 연결 상태는 검증 보고서에서 구분합니다.</p><nav><a href="#policy">정책</a><a href="#stages">구현 순서</a><a href="#tests">테스트</a><a href="../artifacts/paper-trading/browser/report.html">실행 보고서·영상</a></nav>'
    plan += '<h2 id="policy">확정 정책</h2>'+table(['항목','기준'], policies)
    plan += '<h2 id="stages">10단계 구현 순서</h2>'+table(['순서','범위','구현','검증'],[(i+1,*row) for i,row in enumerate(stages)])
    plan += '<h2 id="tests">테스트와 완료 기준</h2>'+table(['분류','확인 내용','실행·증거'],tests)
    plan += '<p>공개 계약·책임 변경은 시퀀스·공통 클래스에, 업무 규칙 변경은 요구사항·OOA에 반영합니다. 발견 사항과 트레이드오프는 <a href="paper_trading_pilot_design.md">파일럿 설계 기록</a>에 남깁니다. 병합·배포는 수행하지 않습니다.</p>'
    (ROOT/'design/paper_trading_pilot_plan.html').write_text(document('모의투자 통합 파일럿 구현·검증 계획',plan),encoding='utf-8')
    ARTIFACT.mkdir(parents=True,exist_ok=True)
    result_path=ARTIFACT/'result.json'
    result=json.loads(result_path.read_text(encoding='utf-8')) if result_path.exists() else {}
    summary_path=ARTIFACT/'checks.json'
    checks=json.loads(summary_path.read_text(encoding='utf-8')) if summary_path.exists() else {}
    try: commit=subprocess.check_output(['git','rev-parse','--short','HEAD'],cwd=ROOT,text=True).strip()
    except Exception: commit='unknown'
    report='<p class="note">브라우저 모바일 에뮬레이션 녹화입니다. 실제 Android 기기 영상이 아닙니다. 실제 React·FastAPI·격리된 SQLite DB를 사용하며 외부 인증·시세는 테스트 대체물입니다.</p>'
    report+=f'<p>보고서 생성: {datetime.now(timezone.utc).isoformat()} · 기준 커밋: {escape(commit)} + 미커밋 파일럿 변경</p>'
    rows=[('브라우저 통합',result.get('result','미실행'),'result.json'),*[(k,str(v),'checks.json') for k,v in checks.items()],('실제 KIS 연결','미검증','로컬 키 미설정'),('Android 실기기','미검증·녹화 범위 제외','사용자 요청에 따라 브라우저 영상만 생성')]
    report+='<label>결과 필터 <select id="result-filter"><option value="all">전체</option><option value="pass">통과</option><option value="pending">미검증·제외</option></select></label><section id="checks">'+table(['검증','결과','근거'],rows)+'</section><script>document.getElementById("result-filter").addEventListener("change",e=>{for(const r of document.querySelectorAll("#checks tbody tr")){const p=/passed|통과/.test(r.cells[1].textContent);r.hidden=e.target.value!=="all"&&((e.target.value==="pass")!==p)}});</script>'
    if result.get('video'):
        source=Path(result['video'])
        if source.exists(): shutil.copyfile(source, ARTIFACT/'browser-validation.webm')
        video='browser-validation.webm'
        report+='<h2>브라우저 검증 영상</h2><video controls preload="metadata" poster="01-start.png" src="'+video+'"></video><p><a href="'+video+'">영상 파일 열기</a> · 소리 없음</p>'
    report+='<h2>화면 증거</h2><label>화면 선택 <select id="screen">'
    images=sorted(p for p in ARTIFACT.glob('*.png') if not p.name.startswith(('report-', 'plan-')))
    for item in images:report+='<option value="'+escape(item.name,quote=True)+'">'+escape(item.stem)+'</option>'
    report+='</select></label><figure><img id="image" alt="실제 브라우저 테스트 화면" style="width:100%;max-width:440px" src="'+(images[0].name if images else '')+'"><figcaption id="caption"></figcaption></figure><script>const s=document.getElementById("screen"),i=document.getElementById("image"),c=document.getElementById("caption");function show(){i.src=s.value;c.textContent=s.selectedOptions[0]?.textContent||""}s.addEventListener("change",show);if(s.options.length)show();</script>'
    report+='<h2>개선·설계 반영</h2>'+table(['발견','반영','후속'],[
        ('응답 유실과 실패 구분','요청 결과 조회·동일 식별값 재시도','공급자·실제 망에서 재검증'),
        ('오프라인 직전 늦은 응답','오프라인 전환 시 조회 세대 무효화','브라우저 회귀 테스트 포함'),
        ('종료·새 시작 중 실패','원자적 보존과 새 생성','동시 종료 검증 유지'),
        ('별도 차트 작업과 모의투자 화면 연결','네 메뉴 공통 탐색·종목 유지·차트에서 매수·매도 입력','원본을 보존하고 작업 내용을 가져옴; 지연 종가와 체결 가격 구분'),
        ('시세·기기 연결 조건','KIS 어댑터 구현, 실제 연결은 미검증','시세 키·장중 실조회 후 판정'),
    ])
    (ARTIFACT/'report.html').write_text(document('모의투자 브라우저 검증 결과',report),encoding='utf-8')
    print(ROOT/'design/paper_trading_pilot_plan.html'); print(ARTIFACT/'report.html')


if __name__=='__main__': main()
