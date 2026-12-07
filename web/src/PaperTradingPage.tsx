import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { BottomNavigation } from './components/BottomNavigation';
import { createPaperApi, errorText, PaperError, type Candidate, type Execution, type PaperApi, type PriceMode, type Practice, type Quote, type Result, type Trade } from './paperApi';
import { readPaperCache, writePaperCache, type PaperCache, type Pending } from './paperCache';
import './paperTrading.css';
import { amount, referenceTotal } from './paperMoney';

const defaultApi = createPaperApi();
const when = (s: string | null | undefined) => s ? new Date(s).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' }) : '—';
const initial: PaperCache = { list: [], details: {}, selected: null };
const REFRESH_MS = 10_000;

function ExecutionPriceInfo({ execution }: { execution: Omit<Execution, 'side'> }) {
  if (!execution.price_source || !execution.price_as_of) return null;
  return <p>{execution.price_source}{execution.price_source === 'Yahoo Finance' ? ' · 지연 시세' : ''}
    {' · 가격 기준 '}{when(execution.price_as_of)}
    {execution.price_halted === null && ' · 거래 상태 미확인'}</p>;
}

export function PaperTradingPage({ owner, onSessionExpired, api = defaultApi }: { owner: string; onSessionExpired: () => void; api?: PaperApi }) {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const requestedSymbol = params.get('symbol') || '';
  const [cache, setCache] = useState<PaperCache>(initial);
  const cacheRef = useRef(cache), ready = useRef(false), sequence = useRef(0), busyRef = useRef(false);
  const [offline, setOffline] = useState(!navigator.onLine), [busy, setBusy] = useState(false);
  const [message, setMessage] = useState(''), [tab, setTab] = useState('현황'), [starting, setStarting] = useState(false);
  const [light, setLight] = useState(false);
  const [cash, setCash] = useState(''), [candidates, setCandidates] = useState<Candidate[]>([]);
  const [symbol, setSymbol] = useState(params.has('side') ? requestedSymbol : ''), [side, setSide] = useState<'buy' | 'sell'>(params.get('side') === 'sell' ? 'sell' : 'buy');
  const [quantity, setQuantity] = useState(''), [reason, setReason] = useState(''), [quote, setQuote] = useState<Quote | null>(null);
  const [priceMode, setPriceMode] = useState<PriceMode>();
  const [quoteError, setQuoteError] = useState(''), [result, setResult] = useState<Result | null>(null);
  const current = cache.selected ? cache.details[cache.selected] : undefined;
  const holding = current?.view.positions.find(p => p.symbol === symbol);
  const active = cache.list.find(p => p.status === 'active');
  useEffect(() => {
    setSymbol(params.has('side') ? requestedSymbol : '');
    setSide(params.get('side') === 'sell' ? 'sell' : 'buy');
    setQuantity(''); setReason('');
  }, [params]);
  function save(next: PaperCache) { cacheRef.current = next; setCache(next); void writePaperCache(owner, next).catch(() => setMessage('기기에 보관하지 못했습니다. 온라인 기능은 계속 사용할 수 있습니다.')); }
  function failure(error: unknown) {
    if (error instanceof PaperError) {
      if (error.status === 401) { onSessionExpired(); return; }
      setMessage(errorText(error.code));
    } else { setOffline(true); setMessage('PC에 연결할 수 없습니다. 이미 받은 정보만 표시합니다.'); }
  }
  async function refresh(selected?: string) {
    const request = ++sequence.current;
    try {
      const [list, eligible] = await Promise.all([api.list(), api.candidates()]);
      const id = selected || (requestedSymbol ? list.find(p => p.status === 'active')?.id : undefined) || cacheRef.current.selected || list.find(p => p.status === 'active')?.id || list[0]?.id || null;
      const detail = id ? await api.detail(id) : null;
      if (request !== sequence.current) return;
      const next = { ...cacheRef.current, list, selected: id, details: { ...cacheRef.current.details, ...(detail ? { [detail.id]: detail } : {}) } };
      save(next); setCandidates(eligible); setOffline(!navigator.onLine);
      if (next.pending) {
        const receipt = await api.receipt(next.pending.id);
        if (request === sequence.current && receipt.error !== 'result_unknown') finish(receipt);
      }
    } catch (e) { if (request === sequence.current) failure(e); }
  }
  useEffect(() => {
    let live = true;
    void readPaperCache(owner).then(old => { if (live && old) { cacheRef.current = old; setCache(old); } }).catch(() => {}).finally(() => { if (live) { ready.current = true; void refresh(); } });
    const update = () => { if (!document.hidden && ready.current && !busyRef.current) void refresh(); };
    const gone = () => { sequence.current++; setOffline(true); };
    const timer = window.setInterval(update, REFRESH_MS);
    window.addEventListener('online', update); window.addEventListener('offline', gone); document.addEventListener('visibilitychange', update);
    return () => { live = false; sequence.current++; clearInterval(timer); window.removeEventListener('online', update); window.removeEventListener('offline', gone); document.removeEventListener('visibilitychange', update); };
  }, [owner, api]);
  useEffect(() => {
    if (!symbol || offline || (!candidates.some(c => c.symbol === symbol && c.buyable) && !holding)) { setQuote(null); return; }
    let live = true;
    async function load() { if (document.hidden) return; try { const r = await api.quote(symbol); if (live) { setQuote(r.quote || r.reference || null); setPriceMode(r.mode); setQuoteError(r.error || ''); } } catch (e) { if (live) { setQuoteError('price_unavailable'); failure(e); } } }
    setQuote(null); setPriceMode(undefined); setQuoteError(''); void load();
    const timer = window.setInterval(load, REFRESH_MS); document.addEventListener('visibilitychange', load);
    return () => { live = false; clearInterval(timer); document.removeEventListener('visibilitychange', load); };
  }, [symbol, offline, api, candidates.some(c => c.symbol === symbol && c.buyable), !!holding]);
  async function submitPending(pending: Pending) {
    if (busyRef.current) return;
    busyRef.current = true; setBusy(true); setMessage(''); setResult(null); sequence.current++;
    save({ ...cacheRef.current, pending });
    try {
      const r = pending.practice ? await api.trade(pending.practice, { ...pending.body as Trade, request_id: pending.id }) : await api.start((pending.body as { initial_cash: string }).initial_cash, pending.id, (pending.body as { previous_id?: string }).previous_id);
      finish(r);
      await refresh(r.practice_id || undefined);
    } catch (e) {
      // A lost response must not be turned into a known failure or resent automatically.
      if (e instanceof PaperError && e.status < 500) { save({ ...cacheRef.current, pending: undefined }); failure(e); }
      else { setMessage(errorText('result_unknown')); setOffline(!(e instanceof PaperError)); }
    } finally { busyRef.current = false; setBusy(false); }
  }
  function finish(r: Result) { save({ ...cacheRef.current, pending: undefined, result: r }); setResult(r); if (!r.ok) setMessage(errorText(r.error)); else { setSymbol(''); setParams(symbol ? { symbol } : {}, { replace: true }); setStarting(false); } }
  async function reconcile() {
    const pending = cacheRef.current.pending; if (!pending || busyRef.current) return;
    setBusy(true); busyRef.current = true;
    try { const r = await api.receipt(pending.id); if (r.error === 'result_unknown') setMessage(errorText(r.error)); else { finish(r); await refresh(r.practice_id); } }
    catch (e) { failure(e); } finally { setBusy(false); busyRef.current = false; }
  }
  const locked = busy || offline || !!cache.pending;
  return <main className={'pt-page' + (light ? ' pt-light' : '')}>
    <header className="pt-heading"><div><p className="pt-kicker">PAPER TRADING · 개인 파일럿</p><h1>내 투자 연습</h1></div><Link to="/app">관심종목·분석</Link></header>
    <p className="pt-policy">수수료·세금·배당 제외 · 정수 수량 · 이동평균 원가 · 정규장 즉시 전량 가상 체결</p>
    <div className="pt-actions"><button onClick={() => { setStarting(true); setSymbol(''); }} disabled={locked}>새 연습</button><button onClick={() => void refresh()} disabled={busy}>연결·현황 다시 확인</button><button aria-pressed={light} onClick={() => setLight(!light)}>{light ? '어두운 화면' : '밝은 화면'}</button></div>
    {offline && <p className="pt-warning" role="status">PC 연결 불가 · 이미 받은 정보의 읽기 전용 화면입니다. 매매와 새 연습은 차단됩니다.</p>}
    {message && <p className="pt-warning" role="alert">{message}</p>}
    {cache.pending && <section className="pt-warning"><h2>완료 여부 미확인</h2><p>같은 요청을 자동으로 다시 보내지 않습니다.</p><button disabled={busy || offline} onClick={() => void reconcile()}>요청 결과 확인</button><button disabled={busy || offline} onClick={() => void submitPending(cache.pending!)}>동일 요청 명시적으로 재시도</button></section>}
    {(starting || (!current && cache.list.length === 0)) && <form className="pt-form" onSubmit={e => { e.preventDefault(); void submitPending({ id: crypto.randomUUID(), practice: null, body: { initial_cash: cash, ...(active ? { previous_id: active.id } : {}) } }); }}>
      <h2>연습 자금을 정해 주세요</h2><p>시작 후 초기 자금을 바꾸거나 추가 입금할 수 없습니다.</p>
      {active && <p className="pt-warning">현재 연습을 종료하고 결과를 보존합니다. 자동 매도하지 않으며, 평가 가격을 확보하지 못하면 기존 연습을 유지합니다.</p>}
      <label>초기 가상 자금 (원)<input inputMode="numeric" value={cash} onChange={e => setCash(e.target.value)} pattern="[0-9]+" required /></label>
      <button className="pt-primary" disabled={locked || !/^[1-9][0-9]*$/.test(cash)}>{busy ? '처리 중…' : active ? '기존 연습 종료하고 시작' : '투자 연습 시작'}</button>
    </form>}
    {result?.ok && <section className="pt-success" role="status"><h2>{result.execution ? `가상 ${result.side === 'buy' ? '매수' : '매도'} 완료` : '투자 연습을 시작했어요'}</h2>{result.execution && <><p>{result.execution.symbol} · {result.execution.quantity}주 · 체결 가격 {amount(result.execution.execution_price)} · 체결 시각 {when(result.execution.executed_at)}</p><ExecutionPriceInfo execution={result.execution} /></>}</section>}
    {current && <>
      <label className="pt-select">투자 연습<select value={cache.selected || ''} disabled={busy} onChange={e => { setSymbol(''); setResult(null); setMessage(''); setStarting(false); save({ ...cacheRef.current, selected: e.target.value }); void refresh(e.target.value); }}>{cache.list.map(p => <option key={p.id} value={p.id}>{when(p.started_at)} · {p.status === 'active' ? '진행 중' : '종료'}</option>)}</select></label>
      <div hidden={!!symbol}><nav className="pt-tabs">{['현황', '기록'].map(t => <button key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>{t}</button>)}</nav>
      <p className="pt-asof">마지막 수신 {when(current.received_at)}{current.status === 'ended' ? ` · 종료 ${when(current.ended_at)} · 종료 당시 결과 고정` : ''}</p>
      {tab === '현황' ? <>
        <div className="pt-total"><span>전체 자산 평가액</span><strong>{amount(current.view.total_assets)}</strong><p>평가손익 {amount(current.view.unrealized_pnl)}</p></div>
        <dl className="pt-stats"><div><dt>현금</dt><dd>{amount(current.view.cash)}</dd></div><div><dt>보유 평가액</dt><dd>{amount(current.view.holdings_value)}</dd></div><div><dt>누적 실현손익</dt><dd>{amount(current.view.realized_pnl)}</dd></div><div><dt>초기 가상 자금</dt><dd>{amount(current.initial_cash)}</dd></div></dl>
        {!current.view.totals_available && <p className="pt-warning">일부 종목의 가격이 없어 전체 합계를 계산할 수 없습니다. 현금과 보유 정보는 유지됩니다.</p>}
        <h2>보유 종목 {current.view.positions.length}</h2>{current.view.positions.length === 0 && <p>보유 종목이 없습니다. 현재 관심 종목에서 첫 매수를 시작하세요.</p>}
        {current.view.positions.map(p => <section className="pt-position" key={p.symbol}><div><h3>{p.symbol}</h3><p>{p.quantity}주 · 총 취득 원가 {amount(p.cost_basis)}</p><p>평가 가격 {amount(p.price)} · 기준 {when(p.price_as_of)}</p>{p.failure && <p>{errorText(p.failure)}</p>}</div><div><strong>평가액 {amount(p.market_value)}</strong><p>평가손익 {amount(p.unrealized_pnl)}</p>{current.status === 'active' && <button disabled={locked} onClick={() => { setSide('sell'); setSymbol(p.symbol); setQuantity(''); setReason(''); setResult(null); }}>가상 매도 {p.symbol}</button>}</div></section>)}
        <p className="pt-policy">누적 실현손익은 이미 현금에 반영되어 전체 자산에 다시 더하지 않습니다.</p>
      </> : <section><h2>완료된 매매 기록</h2>{current.executions.length === 0 && <p>완료된 매매가 없습니다.</p>}{[...current.executions].reverse().map((e, i) => <article className="pt-position" key={i}><div><h3>{e.symbol} · {e.side === 'buy' ? '매수' : '매도'} {e.quantity}주</h3><p>체결 가격 {amount(e.execution_price)} · 앱 체결 시각 {when(e.executed_at)}</p><ExecutionPriceInfo execution={e} /><p>이유: {e.reason || '기록한 이유 없음'}</p></div></article>)}</section>}</div>
      {current.status === 'active' && <>
        <label className="pt-select">매수할 현재 관심 종목<select aria-label="매수할 현재 관심 종목" value={side === 'buy' ? symbol : ''} disabled={locked} onChange={e => { setSide('buy'); setSymbol(e.target.value); setQuantity(''); setReason(''); setResult(null); }}>
          <option value="">{candidates.length === 0 ? '등록된 관심 종목이 없습니다' : candidates.some(c => c.buyable) ? '국내 주식 선택' : '매수 가능한 종목이 없습니다'}</option>
          {candidates.map(c => <option key={c.symbol} value={c.symbol} disabled={!c.buyable}>{c.name === c.symbol ? c.symbol : `${c.name} · ${c.symbol}`}{c.buyable ? '' : c.unavailable_reason === 'security_unverified' ? ' · 종목 정보 확인 필요' : c.unavailable_reason === 'unsupported_market' ? ' · 국내 주식만 지원' : ' · 매수 불가'}</option>)}
        </select></label>
        {candidates.length === 0 && <p className="pt-warning" role="status">현재 관심 종목이 없습니다. <Link to="/app">관심 종목 등록 화면</Link>에서 국내 주식을 등록해 주세요.</p>}
        {candidates.some(c => !c.buyable) && <section className="pt-warning" role="status"><h3>매수할 수 없는 관심 종목</h3>{candidates.filter(c => !c.buyable).map(c => <p key={c.symbol}><strong>{c.name}</strong> · {errorText(c.unavailable_reason || undefined)}</p>)}<Link to="/app">관심 종목 확인</Link></section>}
      </>}
        {symbol && current.status === 'active' && <form className="pt-form" onSubmit={e => { e.preventDefault(); void submitPending({ id: crypto.randomUUID(), practice: current.id, body: { request_id: '', symbol, side, quantity: Number(quantity), reason: reason.trim() || null } as Trade }); }}>
        <button type="button" onClick={() => { setSymbol(''); setParams({}, { replace: true }); }}>현황으로 돌아가기</button>
        <Link to={`/app?section=chart&symbol=${encodeURIComponent(symbol)}`}>이 종목 차트 보기</Link>
        <h2>{symbol} · 가상 {side === 'buy' ? '매수' : '매도'}</h2><p>참고 가격 {amount(quote?.price)} · 기준 {when(quote?.price_as_of)} · {quote?.source}</p>
        {priceMode === 'yahoo_delayed' && <p className="pt-policy">Yahoo 지연 시세로 가상 체결합니다. 당일 정규장 가격 중 최대 30분 지연을 허용합니다.{quote?.halted === null && ' · 거래 상태 미확인'}</p>}
        <p>사용 가능 현금 {amount(current.view.cash)} · 보유 {holding?.quantity || 0}주</p>
        {side === 'buy' && !candidates.some(c => c.symbol === symbol && c.buyable) && <p className="pt-warning">{errorText(candidates.find(c => c.symbol === symbol)?.unavailable_reason || 'ineligible_symbol')}</p>}
        {quoteError && <p className="pt-warning">{errorText(quoteError)}</p>}
        <label>수량 (주)<input aria-label="매매 수량" inputMode="numeric" type="number" min="1" step="1" max={side === 'sell' ? holding?.quantity : undefined} required value={quantity} onChange={e => setQuantity(e.target.value)} /></label>
        {side === 'sell' && <p>표시된 보유 수량 {holding?.quantity}주 <button type="button" onClick={() => setQuantity(String(holding?.quantity || ''))}>전량</button></p>}
        <p>참고 금액 {quote && quantity ? amount(referenceTotal(quote.price, quantity)) : '—'} · 매매 시 서버에서 가격을 다시 확인합니다. 체결 가격은 달라질 수 있습니다.</p>
        <label>매매 이유 · 선택<textarea aria-label="매매 이유" maxLength={2000} value={reason} onChange={e => setReason(e.target.value)} /></label>
        <button className={side === 'buy' ? 'pt-buy' : 'pt-sell'} disabled={locked || (side === 'buy' && !candidates.some(c => c.symbol === symbol && c.buyable)) || (side === 'sell' && !holding?.quantity) || !!quoteError || !quote || !/^[1-9][0-9]*$/.test(quantity)}>{busy ? '처리 중…' : `가상 ${side === 'buy' ? '매수' : '매도'}하기`}</button>
      </form>}
    </>}
    <BottomNavigation value="paper" onChange={section => { if (section === 'paper') { setSymbol(''); setParams({}); return; } navigate(`/app?section=${section}${(symbol || requestedSymbol) ? '&symbol=' + encodeURIComponent(symbol || requestedSymbol) : ''}`); }} />
  </main>;
}
