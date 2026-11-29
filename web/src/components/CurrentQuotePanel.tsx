import { useEffect, useRef, useState } from 'react';
import type { AnalysisResult, WebApi } from '../api';
import type { QuoteSnapshot } from '../quote-session';
import '../../../desktop-demo/src/controllers/quote-session.js';

export function CurrentQuotePanel({ api, symbol, accountId, analysis, analysisPending, analysisError, onSessionExpired }: {
  api: WebApi; symbol: string | null; accountId: string; analysis: AnalysisResult | null;
  analysisPending: boolean; analysisError?: string | null; onSessionExpired: () => void;
}) {
  const element = useRef<HTMLElement>(null);
  const controller = useRef<InstanceType<typeof StockQuote.QuoteSession> | null>(null);
  const expired = useRef(onSessionExpired);
  expired.current = onSessionExpired;
  const [snapshot, setSnapshot] = useState<QuoteSnapshot | null>(null);
  useEffect(() => {
    setSnapshot(null);
    if (!symbol) return;
    const session = new StockQuote.QuoteSession({ request: signal => api.quote(symbol, signal),
      publish: setSnapshot, expired: () => expired.current() });
    controller.current = session;
    let inView = !('IntersectionObserver' in window);
    const visibility = () => session.setVisible(inView && document.visibilityState !== 'hidden');
    const observer = 'IntersectionObserver' in window ? new IntersectionObserver(entries => {
      inView = entries[0]?.isIntersecting ?? false; visibility();
    }) : null;
    if (element.current) observer?.observe(element.current);
    document.addEventListener('visibilitychange', visibility);
    visibility();
    return () => { observer?.disconnect(); document.removeEventListener('visibilitychange', visibility);
      session.dispose(); controller.current = null; };
  }, [api, symbol, accountId]);
  const price = snapshot?.value?.observation;
  const historical = analysis?.symbol === symbol ? analysis : null;
  const amount = historical?.support_levels.latest_close;
  return <section className="quote-panel" ref={element} aria-label="현재가와 분석 가격 비교">
    <div className="quote-heading"><div><p className="eyebrow">정규장 가격 · {symbol || '종목 미선택'}</p>
      <h2>현재 조회 가격과 분석 기록</h2></div>
      <button type="button" disabled={!snapshot?.canRefresh} onClick={() => void controller.current?.refresh()}>가격 새로고침</button></div>
    <div className="quote-grid"><article><h3>현재 조회 가격</h3>
      <strong className="quote-price">{price ? `${Number(price.price).toLocaleString('ko-KR')} ${price.currency}` : '—'}</strong>
      <p aria-live="polite">{StockQuote.quoteStatus(snapshot)}</p>
      {snapshot?.old && <p>가격 기준 120초 초과 · 거래 없음·지연 원인 미확인</p>}
      {snapshot?.delayed && <p>정상 재확인 90초 초과</p>}
      {price && <><p>{price.kind === 'minute_bar' ? `1분봉 기준 ${StockQuote.quoteTime(price.price_time)}` : `${price.session_date} 정규장 일봉 기준 · 체결 시각 미확인`}</p>
        <p>{price.source} · {price.venue} · 확정 여부 미확인</p></>}
      {snapshot?.value?.confirmed_at && <small>정상 재확인 {StockQuote.quoteTime(snapshot.value.confirmed_at)}</small>}
    </article><article><h3>선택한 분석 당시 가격</h3>
      <strong className="quote-price">{typeof amount === 'number' && Number.isFinite(amount) ? amount.toLocaleString('ko-KR') : '—'}</strong>
      {analysisPending ? <p>분석 기록 확인 중 · 아래 값은 이전에 열었던 기록입니다.</p> : null}
      {analysisError && <p>분석 기록 조회 실패 · 표시 중인 기록은 마지막으로 열었던 분석입니다.</p>}
      {historical ? <><p>{historical.chart_basis?.session_date ? `${historical.chart_basis.session_date} · ${historical.chart_basis.interval} 기준` : '가격 기준 거래일 미확인'}</p>
        <p>분석 기록 {StockQuote.quoteTime(historical.analyzed_at)}</p>
        <p>가격 수집 {StockQuote.quoteTime(historical.chart_basis?.collected_at)}</p>
        <small>통화·조정 방식·공급자: 저장 기록에 근거 없음</small></> : <p>저장된 분석을 선택하면 당시 가격이 표시됩니다.</p>}
    </article></div>
    <p className="quote-note">화면을 보는 동안 정규장 30초 간격으로 확인합니다. 1분봉 가격은 실시간 체결가가 아닙니다. 분석 기록은 변경하지 않으며 서로 다른 가격 기준을 단순 수익률로 계산하지 않습니다.</p>
  </section>;
}
