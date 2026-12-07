import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { createPaperApi, errorText, PaperError, type Candidate, type Practice, type Quote } from '../paperApi';
import { amount } from '../paperMoney';

const api = createPaperApi();
// Read-only preview. The execution endpoint always rechecks eligibility and price.
export function ChartTradingActions({ symbol, onSessionExpired }: { symbol: string; onSessionExpired: () => void }) {
  const navigate = useNavigate();
  const [state, setState] = useState<{ symbol: string; practice?: Practice; candidate?: Candidate; quote?: Quote; error?: string; ready?: boolean }>({ symbol });
  useEffect(() => {
    let live = true;
    async function load() {
      if (document.hidden) return;
      try {
        const [list, candidates] = await Promise.all([api.list(), api.candidates()]);
        const active = list.find(p => p.status === 'active');
        const practice = active ? await api.detail(active.id) : undefined;
        const candidate = candidates.find(c => c.symbol === symbol);
        const held = practice?.view.positions.some(p => p.symbol === symbol);
        const quote = candidate?.buyable || held ? await api.quote(symbol) : undefined;
        if (live) setState({ symbol, practice, candidate, quote: quote?.quote || quote?.reference || undefined, error: quote?.error, ready: true });
      } catch (error) {
        if (!live) return;
        if (error instanceof PaperError && error.status === 401) { onSessionExpired(); return; }
        setState({ symbol, error: error instanceof PaperError ? error.code : 'price_unavailable' });
      }
    }
    setState({ symbol }); void load();
    const timer = window.setInterval(load, 10000);
    document.addEventListener('visibilitychange', load); window.addEventListener('online', load);
    return () => { live = false; clearInterval(timer); document.removeEventListener('visibilitychange', load); window.removeEventListener('online', load); };
  }, [symbol, onSessionExpired]);
  const current = state.symbol === symbol ? state : { symbol };
  const holding = current.practice?.view.positions.find(p => p.symbol === symbol);
  const open = (side: 'buy' | 'sell') => navigate(`/app/paper?symbol=${encodeURIComponent(symbol)}&side=${side}`);
  return <section className="chart-trading" aria-label="선택 종목 모의투자">
    <h3>내 투자 연습 · {symbol}</h3>
    <p>보유 {holding?.quantity ?? 0}주 · 사용 가능 현금 {amount(current.practice?.view.cash ?? null)}</p>
    <p>매매용 참고 가격 {amount(current.quote?.price ?? null)}{current.quote && ` · ${current.quote.source} · ${new Date(current.quote.price_as_of).toLocaleString('ko-KR')}`}</p>
    <p className="chart-source">차트의 지연 종가와 별도로 조회합니다. 매매 요청 때 현재 가격을 다시 확인합니다.</p>
    {current.error && <p role="status">{errorText(current.error)}</p>}
    {current.candidate && !current.candidate.buyable && <p role="status">{errorText(current.candidate.unavailable_reason || 'ineligible_symbol')}</p>}
    {current.ready && !current.practice ? <button className="primary-button" onClick={() => navigate('/app/paper')}>투자 연습 시작하기</button> : <div className="chart-trade-buttons">
      <button className="chart-buy" disabled={!current.practice || !current.candidate?.buyable || !navigator.onLine} onClick={() => open('buy')}>가상 매수</button>
      <button className="chart-sell" disabled={!holding?.quantity || !navigator.onLine} onClick={() => open('sell')}>가상 매도</button>
    </div>}
  </section>;
}
