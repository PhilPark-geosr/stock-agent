import type { ChartInterval, ChartPeriod } from '../api';
import type { ChartStyle } from './PriceChart';

export function ChartToolbar({ period, interval, style, onPeriod, onInterval, onStyle, onRefresh }: {
  period: ChartPeriod; interval: ChartInterval; style: ChartStyle;
  onPeriod: (value: ChartPeriod) => void; onInterval: (value: ChartInterval) => void; onStyle: (value: ChartStyle) => void; onRefresh: () => void;
}) {
  return <div className="chart-toolbar">
    <div className="chart-periods" role="group" aria-label="조회 기간">{([['1mo', '1개월'], ['3mo', '3개월'], ['6mo', '6개월'], ['1y', '1년'], ['5y', '5년']] as const).map(([value, label]) =>
      <button type="button" key={value} aria-pressed={period === value} onClick={() => onPeriod(value)}>{label}</button>)}</div>
    <label>봉 주기 <select value={interval} onChange={event => onInterval(event.target.value as ChartInterval)}><option value="1d">일봉</option><option value="1wk">주봉</option><option value="1mo">월봉</option></select></label>
    <label>차트 유형 <select value={style} onChange={event => onStyle(event.target.value as ChartStyle)}><option value="candles">캔들</option><option value="line">선</option></select></label>
    <button type="button" onClick={onRefresh}>새로고침</button>
  </div>;
}
