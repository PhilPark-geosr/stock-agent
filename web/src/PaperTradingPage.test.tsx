import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { PaperTradingPage } from './PaperTradingPage';
import type { Candidate, PaperApi, Practice } from './paperApi';

vi.mock('./paperCache', () => ({ readPaperCache: vi.fn().mockResolvedValue(undefined), writePaperCache: vi.fn().mockResolvedValue(undefined) }));

const practice: Practice = { id:'practice', status:'active', initial_cash:'1000000', started_at:'2026-11-16T00:00:00Z', ended_at:null,
  version:0, received_at:'2026-11-16T00:00:00Z', executions:[], view:{cash:'1000000',realized_pnl:'0',positions:[],totals_available:true,holdings_value:'0',total_assets:'1000000',unrealized_pnl:'0'} };
function api(rows: Candidate[]): PaperApi {
  return { list:vi.fn().mockResolvedValue([practice]), detail:vi.fn().mockResolvedValue(practice), candidates:vi.fn().mockResolvedValue(rows),
    quote:vi.fn(), start:vi.fn(), trade:vi.fn(), receipt:vi.fn() };
}

describe('paper watchlist availability', () => {
  it('opens a buy deep link for the selected symbol and keeps execution guarded', async () => {
    const service = api([{symbol:'005930.KS',name:'삼성전자',buyable:true,unavailable_reason:null}]);
    service.quote = vi.fn().mockResolvedValue({ok:true,quote:{price:'50000',price_as_of:'2026-11-16T01:00:00Z',source:'test'}});
    render(<MemoryRouter initialEntries={['/app/paper?symbol=005930.KS&side=buy']}><PaperTradingPage owner="member" onSessionExpired={vi.fn()} api={service} /></MemoryRouter>);
    expect(await screen.findByRole('heading',{name:'005930.KS · 가상 매수'})).toBeVisible();
    expect(screen.getByRole('heading',{name:'보유 종목 0',hidden:true})).not.toBeVisible();
    expect(screen.getByRole('link',{name:'이 종목 차트 보기'})).toHaveAttribute('href','/app?section=chart&symbol=005930.KS');
    await waitFor(()=>expect(service.quote).toHaveBeenCalledWith('005930.KS'));
    expect(screen.getByRole('button',{name:'가상 매수하기'})).toBeDisabled();
    expect(service.trade).not.toHaveBeenCalled();
  });
  it('does not bypass unverified-symbol eligibility through a direct URL', async () => {
    const service = api([{symbol:'005930.KS',name:'005930.KS',buyable:false,unavailable_reason:'security_unverified'}]);
    render(<MemoryRouter initialEntries={['/app/paper?symbol=005930.KS&side=buy']}><PaperTradingPage owner="member" onSessionExpired={vi.fn()} api={service} /></MemoryRouter>);
    expect(await screen.findByRole('heading',{name:'005930.KS · 가상 매수'})).toBeVisible();
    expect(screen.getByRole('button',{name:'가상 매수하기'})).toBeDisabled();
    expect(service.quote).not.toHaveBeenCalled(); expect(service.trade).not.toHaveBeenCalled();
  });
  it('shows an unlinked legacy symbol and explains why it cannot be selected', async () => {
    render(<MemoryRouter><PaperTradingPage owner="member" onSessionExpired={vi.fn()} api={api([{symbol:'005930.KS',name:'005930.KS',buyable:false,unavailable_reason:'security_unverified'}])} /></MemoryRouter>);
    expect(await screen.findByRole('option',{name:'005930.KS · 종목 정보 확인 필요'})).toBeDisabled();
    expect(screen.getByText(/기존 관심 종목이 국내 종목 기준정보와 연결되지 않았습니다/)).toBeVisible();
    expect(screen.getByRole('option',{name:'매수 가능한 종목이 없습니다'})).toBeInTheDocument();
    expect(screen.getByRole('link',{name:'관심 종목 확인'})).toBeVisible();
  });
  it('distinguishes no subscriptions from ineligible subscriptions', async () => {
    render(<MemoryRouter><PaperTradingPage owner="member" onSessionExpired={vi.fn()} api={api([])} /></MemoryRouter>);
    expect(await screen.findByRole('option',{name:'등록된 관심 종목이 없습니다'})).toBeInTheDocument();
    expect(screen.getByRole('link',{name:'관심 종목 등록 화면'})).toBeVisible();
    expect(screen.queryByText('매수할 수 없는 관심 종목')).not.toBeInTheDocument();
  });
});
