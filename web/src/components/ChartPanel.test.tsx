import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { ApiError, type ChartData, type WebApi } from '../api';
import { ChartPanel } from './ChartPanel';

vi.mock('./PriceChart', () => ({ PriceChart: ({ symbol, bars }: { symbol: string; bars: { close: number }[] }) => <div data-testid="price-chart">{symbol}:{bars[0]?.close}</div> }));
const items = [{ id: 1, symbol: 'MSFT', created_at: '' }, { id: 2, symbol: 'AAPL', created_at: '' }];
const data = (symbol = 'MSFT', close = 100): ChartData => ({ symbol, period: '3mo', interval: '1d', data_time: '2026-10-23T00:00:00Z', source: 'yfinance', delayed: true, records: [{ time: '2026-10-23T00:00:00Z', open: 99, high: 105, low: 98, close, volume: 1000 }] });
function props(chart = vi.fn().mockResolvedValue(data())) {
  return { api: { chart } as unknown as WebApi, items, symbol: 'MSFT', onSelect: vi.fn(), onSessionExpired: vi.fn(), onWatchlist: vi.fn() };
}

describe('watchlist chart requests', () => {
  it('aborts earlier symbol and period requests and ignores their late results', async () => {
    const pending: { resolve: (data: ChartData) => void; signal: AbortSignal }[] = [];
    const chart = vi.fn().mockImplementation((_symbol, _period, _interval, signal) => new Promise<ChartData>(resolve => { pending.push({ resolve, signal }); }));
    const input = props(chart);
    const view = render(<ChartPanel {...input} />);
    view.rerender(<ChartPanel {...input} symbol="AAPL" />);
    expect(pending[0].signal.aborted).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: '1년' }));
    expect(pending[1].signal.aborted).toBe(true);
    await act(async () => { pending[2].resolve(data('AAPL', 200)); });
    expect(screen.getByTestId('price-chart')).toHaveTextContent('AAPL:200');
    await act(async () => { pending[0].resolve(data()); pending[1].resolve(data('AAPL', 150)); });
    expect(screen.getByTestId('price-chart')).toHaveTextContent('AAPL:200');
    expect(chart).toHaveBeenLastCalledWith('AAPL', '1y', '1d', expect.any(AbortSignal));
  });

  it('retries failed data and changes the interval without generating analysis', async () => {
    const chart = vi.fn().mockRejectedValueOnce(new ApiError(502)).mockResolvedValue(data());
    render(<ChartPanel {...props(chart)} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('차트를 불러오지 못했습니다');
    fireEvent.click(screen.getByRole('button', { name: '다시 시도' }));
    expect(await screen.findByTestId('price-chart')).toBeVisible();
    fireEvent.change(screen.getByLabelText('봉 주기'), { target: { value: '1wk' } });
    await waitFor(() => expect(chart).toHaveBeenLastCalledWith('MSFT', '3mo', '1wk', expect.any(AbortSignal)));
    expect(screen.getByText(/지연 시세/)).toBeVisible();
  });

  it('reports an expired session and does not retry it automatically', async () => {
    const input = props(vi.fn().mockRejectedValue(new ApiError(401)));
    render(<ChartPanel {...input} />);
    await waitFor(() => expect(input.onSessionExpired).toHaveBeenCalledOnce());
    expect(input.api.chart).toHaveBeenCalledOnce();
  });

  it('guides an empty watchlist and shows a missing price range explicitly', async () => {
    const input = props();
    const view = render(<ChartPanel {...input} items={[]} symbol={null} />);
    expect(input.api.chart).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: '관심종목 추가하기' }));
    expect(input.onWatchlist).toHaveBeenCalledOnce();
    input.api.chart = vi.fn().mockResolvedValue({ ...data(), records: [] });
    view.rerender(<ChartPanel {...input} />);
    expect(await screen.findByText('선택한 기간의 시세 데이터가 없습니다.')).toBeVisible();
    expect(screen.queryByTestId('price-chart')).not.toBeInTheDocument();
  });
});
