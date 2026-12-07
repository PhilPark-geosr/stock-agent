import { useEffect, useRef, useState } from 'react';
import { CandlestickSeries, ColorType, HistogramSeries, LineSeries, createChart } from 'lightweight-charts';
import type { ChartBar } from '../api';

export type ChartStyle = 'candles' | 'line';
export function PriceChart({ bars, style, symbol }: { bars: ChartBar[]; style: ChartStyle; symbol: string }) {
  const container = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<ChartBar | null>(null);
  useEffect(() => {
    if (!container.current) return;
    setHover(null);
    const chart = createChart(container.current, {
      autoSize: true, height: 440,
      layout: { background: { type: ColorType.Solid, color: '#ffffff' }, textColor: '#657184', attributionLogo: true },
      grid: { vertLines: { color: '#f0f2f5' }, horzLines: { color: '#f0f2f5' } },
      timeScale: { borderColor: '#e0e4eb' }, rightPriceScale: { borderColor: '#e0e4eb', scaleMargins: { top: 0.08, bottom: 0.25 } },
      localization: { locale: 'ko-KR' },
    });
    // The chart API preserves the exchange offset for daily/weekly/monthly bars.
    const time = (bar: ChartBar) => bar.time.slice(0, 10);
    if (style === 'candles') {
      const series = chart.addSeries(CandlestickSeries, { upColor: '#089981', downColor: '#f23645', borderVisible: false, wickUpColor: '#089981', wickDownColor: '#f23645' });
      series.setData(bars.map(bar => ({ ...bar, time: time(bar) })));
    } else {
      const series = chart.addSeries(LineSeries, { color: '#2962ff', lineWidth: 2 });
      series.setData(bars.map(bar => ({ time: time(bar), value: bar.close })));
    }
    const volume = chart.addSeries(HistogramSeries, { priceFormat: { type: 'volume' }, priceScaleId: 'volume' });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    volume.setData(bars.map(bar => ({ time: time(bar), value: bar.volume, color: bar.close >= bar.open ? '#08998144' : '#f2364544' })));
    const byTime = new Map(bars.map(bar => [time(bar), bar]));
    chart.subscribeCrosshairMove(event => {
      const date = event.time && typeof event.time === 'object' ? `${event.time.year}-${String(event.time.month).padStart(2, '0')}-${String(event.time.day).padStart(2, '0')}` : String(event.time ?? '');
      setHover(byTime.get(date) ?? null);
    });
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [bars, style]);
  const bar = hover ?? bars.at(-1);
  return <div>
    {bar && <p className="chart-ohlc" aria-live="off"><span>{bar.time.slice(0, 10)} (거래일)</span> 시 {bar.open.toLocaleString()} · 고 {bar.high.toLocaleString()} · 저 {bar.low.toLocaleString()} · 종 {bar.close.toLocaleString()} · 거래량 {bar.volume.toLocaleString()}</p>}
    <div className="price-chart" ref={container} role="img" aria-label={`${symbol} ${style === 'candles' ? '캔들' : '선'} 차트와 거래량. 드래그로 이동하고 핀치 또는 스크롤로 확대할 수 있습니다.`} />
    <p className="chart-attribution"><a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">TradingView Lightweight Charts™</a> · Copyright (с) 2025 TradingView, Inc.</p>
  </div>;
}
