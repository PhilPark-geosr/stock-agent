import { useEffect, useState } from 'react';
import { ApiError, type ChartData, type ChartInterval, type ChartPeriod, type WatchlistItem, type WebApi } from '../api';
import { PriceChart, type ChartStyle } from './PriceChart';
import { ChartToolbar } from './ChartToolbar';
import { WatchlistSymbolPicker } from './WatchlistSymbolPicker';

export function ChartPanel({ api, items, symbol, onSelect, onSessionExpired, onWatchlist }: {
  api: WebApi; items: WatchlistItem[]; symbol: string | null; onSelect: (symbol: string) => void; onSessionExpired: () => void; onWatchlist: () => void;
}) {
  const [period, setPeriod] = useState<ChartPeriod>('3mo');
  const [interval, setInterval] = useState<ChartInterval>('1d');
  const [style, setStyle] = useState<ChartStyle>('candles');
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState<{ key: string; data?: ChartData; error?: string }>({ key: '' });
  const key = `${symbol}/${period}/${interval}/${revision}`;
  useEffect(() => {
    if (!symbol) return;
    const controller = new AbortController();
    setState({ key });
    api.chart(symbol, period, interval, controller.signal).then(data => {
      if (!controller.signal.aborted) setState({ key, data });
    }, error => {
      if (controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) { onSessionExpired(); return; }
      setState({ key, error: error instanceof ApiError && error.status === 403 ? '이 종목의 차트를 볼 권한이 없습니다. 관심종목을 확인해 주세요.' : '차트를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.' });
    });
    return () => controller.abort();
  }, [api, symbol, period, interval, revision, key, onSessionExpired]);
  const data = state.key === key ? state.data : undefined;
  const error = state.key === key ? state.error : undefined;
  return <section className="chart-panel" aria-labelledby="chart-title">
    <div className="panel-heading"><div><p className="step-label">MARKET CHART</p><h2 id="chart-title">관심종목 차트</h2></div><WatchlistSymbolPicker items={items} value={symbol} onChange={onSelect} /></div>
    {!symbol ? <div className="empty-state"><p>관심종목을 추가하면 가격 흐름을 확인할 수 있습니다.</p><button type="button" className="secondary-button" onClick={onWatchlist}>관심종목 추가하기</button></div> : <>
      <ChartToolbar period={period} interval={interval} style={style} onPeriod={setPeriod} onInterval={setInterval} onStyle={setStyle} onRefresh={() => setRevision(value => value + 1)} />
      {error ? <div role="alert" className="notice error">{error} <button type="button" onClick={() => setRevision(value => value + 1)}>다시 시도</button></div> : !data ? <p role="status" className="chart-placeholder">차트를 불러오는 중…</p> : !data.records.length ? <p className="chart-placeholder">선택한 기간의 시세 데이터가 없습니다.</p> : <>
        <div className="chart-quote"><strong>{symbol}</strong><span>{data.records.at(-1)!.close.toLocaleString('ko-KR', { maximumFractionDigits: 4 })}</span><small>마지막 봉 종가 · 거래 통화 기준</small></div>
        <PriceChart bars={data.records} style={style} symbol={symbol} />
        <p className="chart-source">{data.source} · 지연 시세 · 마지막 데이터 {new Date(data.data_time).toLocaleString('ko-KR')} · 실시간 자동 갱신 없음</p>
      </>}
    </>}
  </section>;
}
