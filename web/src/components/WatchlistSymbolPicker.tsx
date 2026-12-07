import type { WatchlistItem } from '../api';

export function WatchlistSymbolPicker({ items, value, onChange }: { items: WatchlistItem[]; value: string | null; onChange: (symbol: string) => void }) {
  return <label className="chart-symbol-picker">관심종목
    <select aria-label="관심종목 선택" value={value ?? ''} onChange={event => onChange(event.target.value)} disabled={!items.length}>
      {!items.length && <option value="">등록된 종목 없음</option>}
      {items.map(item => <option key={item.id} value={item.symbol}>{item.symbol}</option>)}
    </select>
  </label>;
}
