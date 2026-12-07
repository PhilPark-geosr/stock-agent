export interface Position { symbol: string; quantity: number; cost_basis: string; price: string | null; price_as_of: string | null; market_value: string | null; unrealized_pnl: string | null; failure: string | null }
export interface Execution { side: 'buy' | 'sell'; symbol: string; quantity: number; execution_price: string; executed_at: string; reason: string | null; price_source?: string; price_as_of?: string; price_halted?: boolean | null }
export interface PracticeSummary { id: string; status: 'active' | 'ended'; initial_cash: string; started_at: string; ended_at: string | null }
export interface Practice extends PracticeSummary { version: number; received_at: string; executions: Execution[]; view: { cash: string; realized_pnl: string; positions: Position[]; totals_available: boolean; holdings_value: string | null; total_assets: string | null; unrealized_pnl: string | null } }
export interface Candidate { symbol: string; name: string; buyable: boolean; unavailable_reason: string | null }
export type PriceMode = 'kis_realtime' | 'yahoo_delayed';
export interface Quote { price: string; price_as_of: string; source: string; halted?: boolean | null }
export interface Trade { side: 'buy' | 'sell'; symbol: string; quantity: number; reason: string | null; request_id: string }
export interface Result { ok: boolean; error?: string; practice_id?: string; side?: string; execution?: Omit<Execution, 'side'> }
export class PaperError extends Error { constructor(public status: number, public code: string) { super(code); } }
export const errors: Record<string, string> = {
  pilot_disabled: '모의투자 파일럿이 활성화되지 않았습니다.', insufficient_cash: '현금이 부족합니다. 수량을 줄여 주세요.',
  insufficient_quantity: '보유 수량이 부족합니다. 최신 현황을 확인해 주세요.', price_unavailable: '현재 가격을 확인하지 못했습니다. 다시 조회해 주세요.',
  stale_price: '매매·평가에 사용하기에는 오래된 가격입니다.', invalid_price: '가격 정보를 사용할 수 없습니다.', trading_halted: '거래 중단 종목입니다.',
  trading_status_unknown: '거래 상태를 확인할 수 없습니다.',
  outside_regular_session: '정규장에 형성된 가격을 확인하지 못했습니다.',
  market_closed: '국내 정규장 중에만 가상 매매할 수 있습니다.', practice_ended: '종료된 연습에는 매매할 수 없습니다.',
  ineligible_symbol: '현재 관심 종목에 등록된 국내 주식만 매수할 수 있습니다.', active_practice_exists: '진행 중인 연습이 있습니다.',
  valuation_unavailable: '모든 보유 종목을 평가할 수 있어야 새 연습을 시작할 수 있습니다. 기존 연습을 유지합니다.',
  state_changed: '현황이 변경되었습니다. 최신 정보를 확인한 뒤 다시 요청해 주세요.', request_conflict: '같은 요청 번호에 다른 내용을 사용할 수 없습니다.',
  result_unknown: '완료 여부를 아직 확인하지 못했습니다. 같은 요청을 자동으로 다시 보내지 않습니다.', invalid_input: '금액·수량·입력을 확인해 주세요.',
  security_unverified: '종목 정보 확인 필요 — 기존 관심 종목이 국내 종목 기준정보와 연결되지 않았습니다. 기준정보를 준비한 뒤 관심 종목을 다시 등록해야 매수할 수 있습니다.',
  security_changed: '등록 당시와 종목 정보가 달라졌습니다. 관심 종목을 확인해 주세요.',
  unsupported_market: '현재 모의투자 매수는 국내 주식만 지원합니다.',
  security_inactive: '현재 매수할 수 있는 상장 주식인지 확인할 수 없습니다.',
};
export function errorText(code?: string) { return errors[code || ''] || '요청을 처리하지 못했습니다. 연결과 입력을 확인해 주세요.'; }
export function createPaperApi(request: typeof fetch = fetch.bind(globalThis)) {
  async function call<T>(path: string, body?: unknown): Promise<T> {
    const response = await request('/paper' + path, { credentials: 'same-origin', cache: 'no-store',
      ...(body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
    const data = await response.json().catch(() => null);
    if (!response.ok) throw new PaperError(response.status, data?.detail?.code || 'invalid_input');
    return data as T;
  }
  return {
    list: () => call<PracticeSummary[]>('/practices'),
    detail: (id: string) => call<Practice>('/practices/' + id),
    candidates: () => call<Candidate[]>('/candidates'),
    quote: (symbol: string) => call<{ ok: boolean; error?: string; quote: Quote | null; reference?: Quote | null; mode?: PriceMode }>('/quotes/' + encodeURIComponent(symbol)),
    start: (initial_cash: string, request_id: string, previous_id?: string) => call<Result>('/practices', { initial_cash, request_id, previous_id }),
    trade: (id: string, trade: Trade) => call<Result>('/practices/' + id + '/executions', trade),
    receipt: (id: string) => call<Result>('/requests/' + id),
  };
}
export type PaperApi = ReturnType<typeof createPaperApi>;
