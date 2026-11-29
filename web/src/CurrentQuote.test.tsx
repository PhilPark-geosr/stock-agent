import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CurrentQuotePanel } from './components/CurrentQuotePanel';
import { createApi, type AnalysisResult, type QuoteView } from './api';
import type { QuoteSnapshot } from './quote-session';

function quote(overrides: Partial<QuoteView> = {}): QuoteView {
  const now = Date.now(), iso = (delta: number) => new Date(now + delta).toISOString();
  return { symbol: '005930.KS', observation: { symbol: '005930.KS', price: '73000', currency: 'KRW',
    source: '한국투자증권', venue: 'KRX', kind: 'minute_bar', price_time: iso(0), session_date: '2026-11-27',
    adjustment: 'provider_original', finality: 'unknown' }, refresh_state: 'success', reason: null,
    market_state: 'continuous', freshness: 'recent', reconfirm_delayed: false,
    confirmed_at: iso(0), evaluated_at: iso(0), next_refresh_at: iso(30000), manual_after: iso(10000),
    session_open: iso(-3600000), session_close: iso(3600000), ...overrides };
}
const sessions: Array<InstanceType<typeof StockQuote.QuoteSession>> = [];
function start(request = vi.fn().mockImplementation(async () => quote())) {
  const publish = vi.fn(), expired = vi.fn();
  const session = new StockQuote.QuoteSession({ request, publish, expired });
  sessions.push(session); session.setVisible(true);
  return { session, request, publish, expired, latest: () => publish.mock.calls.at(-1)![0] as QuoteSnapshot };
}
const flush = () => act(async () => { await vi.advanceTimersByTimeAsync(0); });
beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date('2026-11-27T01:00:00Z')); });
afterEach(() => { sessions.splice(0).forEach(s => s.dispose()); vi.useRealTimers(); vi.restoreAllMocks(); });

describe('shared visible quote session', () => {
  it('uses Naver response deadlines and thresholds rather than fixed KIS values', async () => {
    const value = quote({ provider: 'naver', refresh_seconds: 70, reconfirm_seconds: 210,
      old_price_seconds: 120, manual_after: '2026-11-27T01:01:10Z', next_refresh_at: '2026-11-27T01:01:10Z' });
    value.observation = { ...value.observation!, kind: 'quote' };
    const request = vi.fn().mockResolvedValueOnce(value).mockRejectedValue(new Error('offline'));
    const { session, latest } = start(request); await flush();
    await vi.advanceTimersByTimeAsync(69000); await session.refresh();
    expect(request).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1000); expect(request).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(50000); expect(latest().old).toBe(false);
    await vi.advanceTimersByTimeAsync(1000); expect(latest().old).toBe(true);
    expect(latest().delayed).toBe(false);
    await vi.advanceTimersByTimeAsync(89000); expect(latest().delayed).toBe(false);
    await vi.advanceTimersByTimeAsync(1000); expect(latest().delayed).toBe(true);
    expect(StockQuote.quoteNote(value)).toContain('70초');
    expect(StockQuote.quoteNote(value)).toContain('비공식');
    expect(StockQuote.quoteBasis(value.observation)).toContain('공급자 시세 기준');
    expect(StockQuote.quoteBasis(value.observation)).not.toContain('1분봉');
  });
  it('stops on provider access refusal without asking for a brokerage account', async () => {
    const request = vi.fn().mockResolvedValue(quote({ provider: 'naver', refresh_state: 'failure', reason: 'provider_access', next_refresh_at: null }));
    const { latest } = start(request); await flush();
    await vi.advanceTimersByTimeAsync(300000);
    expect(request).toHaveBeenCalledTimes(1); expect(latest().canRefresh).toBe(false);
    expect(StockQuote.quoteStatus(latest())).toContain('접근을 허용하지 않아');
  });
  it('polls at 30 seconds, deduplicates manual reads, stops hidden and respects resume cooldown', async () => {
    const { session, request } = start(); await flush();
    await session.refresh(); expect(request).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(30000); expect(request).toHaveBeenCalledTimes(2);
    session.setVisible(false); await vi.advanceTimersByTimeAsync(60000); expect(request).toHaveBeenCalledTimes(2);
    session.setVisible(true); await flush(); expect(request).toHaveBeenCalledTimes(3);
    session.setVisible(false); session.setVisible(true); await flush(); expect(request).toHaveBeenCalledTimes(3);
  });
  it('retains price on failure, ages it locally and obeys backoff', async () => {
    const request = vi.fn().mockResolvedValueOnce(quote()).mockRejectedValue(new Error('offline'));
    const { session, latest } = start(request); await flush();
    await vi.advanceTimersByTimeAsync(30000);
    expect(latest().value?.observation?.price).toBe('73000'); expect(latest().error).toBe('network_failure');
    await session.refresh(); expect(request).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(60000); expect(latest().delayed).toBe(false);
    await vi.advanceTimersByTimeAsync(1000); expect(latest().delayed).toBe(true);
    await vi.advanceTimersByTimeAsync(30000); expect(latest().old).toBe(true);
    expect(request).toHaveBeenCalledTimes(3);
  });
  it.each([401, 403, 422])('clears previous price and stops on HTTP %i', async status => {
    const request = vi.fn().mockResolvedValueOnce(quote()).mockRejectedValue(Object.assign(new Error(), { status }));
    const { latest, expired } = start(request); await flush(); await vi.advanceTimersByTimeAsync(30000);
    expect(latest().value).toBeNull(); expect(latest().canRefresh).toBe(false);
    expect(expired).toHaveBeenCalledTimes(status === 401 ? 1 : 0);
    await vi.advanceTimersByTimeAsync(300000); expect(request).toHaveBeenCalledTimes(2);
  });
  it('discards late responses after a symbol/account session is disposed', async () => {
    let resolve!: (v: QuoteView) => void;
    const { session, publish } = start(vi.fn(() => new Promise<QuoteView>(r => { resolve = r; })));
    session.dispose(); const calls = publish.mock.calls.length;
    resolve(quote()); await flush(); expect(publish).toHaveBeenCalledTimes(calls);
  });
  it('shows updating with the previous price and times out stalled reads', async () => {
    const request = vi.fn().mockResolvedValueOnce(quote()).mockImplementation(() => new Promise(() => {}));
    const { latest } = start(request); await flush(); await vi.advanceTimersByTimeAsync(30000);
    expect(latest().busy).toBe(true); expect(latest().value?.observation?.price).toBe('73000');
    await vi.advanceTimersByTimeAsync(15000); expect(latest().busy).toBe(false);
    expect(latest().error).toBe('network_failure');
  });
  it('honors provider deadlines even after hiding and resuming', async () => {
    const request = vi.fn().mockResolvedValue(quote({ refresh_state: 'failure', reason: 'provider_limit',
      manual_after: '2026-11-27T01:04:00Z', next_refresh_at: '2026-11-27T01:04:00Z' }));
    const { session } = start(request); await flush();
    session.setVisible(false); await vi.advanceTimersByTimeAsync(120000); session.setVisible(true);
    await vi.advanceTimersByTimeAsync(119000); expect(request).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(1000); expect(request).toHaveBeenCalledTimes(2);
  });
  it('does not label a weekend daily close stale or poll continuously', async () => {
    const response = quote({ market_state: 'holiday', freshness: 'last_regular', next_refresh_at: null });
    response.observation = { ...response.observation!, kind: 'daily_close', price_time: null };
    const { request, latest } = start(vi.fn().mockResolvedValue(response)); await flush();
    await vi.advanceTimersByTimeAsync(300000);
    expect(request).toHaveBeenCalledTimes(1); expect(latest().old).toBe(false); expect(latest().delayed).toBe(false);
  });
});

it('renders independent prices, retains the chosen analysis and never runs AI', async () => {
  const api = createApi(); api.quote = vi.fn().mockImplementation(async () => quote()); api.runAnalysis = vi.fn();
  const analysis = { id: 7, symbol: '005930.KS', analyzed_at: '2026-11-26T01:00:00Z',
    support_levels: { latest_close: 71000 }, chart_basis: { interval: '1d', session_date: '2026-11-25', source_timezone: 'Asia/Seoul', finality: 'unknown' },
    data_timestamp: null, overall_judgment: 'neutral', summary: '', should_alert: false, triggered_alerts: [],
    shared_safe: true, key_reasons: [], risk_factors: [], alert_reason: null, raw_result: null } satisfies AnalysisResult;
  const view = render(<CurrentQuotePanel api={api} symbol="005930.KS" accountId="owner" analysis={analysis} analysisPending={false} onSessionExpired={vi.fn()} />);
  await flush(); expect(screen.getByText('73,000 KRW')).toBeInTheDocument(); expect(screen.getByText('71,000')).toBeInTheDocument();
  expect(screen.getByRole('button', { name: '가격 새로고침' })).toBeDisabled();
  await act(async () => { await vi.advanceTimersByTimeAsync(10000); });
  fireEvent.click(screen.getByRole('button', { name: '가격 새로고침' })); await flush();
  expect(api.quote).toHaveBeenCalledTimes(2); expect(api.runAnalysis).not.toHaveBeenCalled();
  expect(analysis.support_levels.latest_close).toBe(71000); view.unmount();
});

it('uses an authenticated no-store GET with a cancellation signal', async () => {
  const request = vi.fn().mockResolvedValue(new Response(JSON.stringify(quote()), { status: 200 }));
  const signal = new AbortController().signal;
  await createApi({ request }).quote('005930.KS', signal);
  expect(request).toHaveBeenCalledWith('/stocks/005930.KS/quote', { credentials: 'same-origin', cache: 'no-store', signal });
});
