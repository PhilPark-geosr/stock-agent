// Shared by Electron and the web build. Deadlines use the server clock.
(() => {
  class QuoteSession {
    constructor({ request, publish, expired = () => {} }) {
      Object.assign(this, { request, publish, expired, value: null, error: null, busy: false,
        visible: false, dead: false, terminal: false, failures: 0, allowed: 0, next: 0, offset: 0 });
    }
    now() { return Date.now() + this.offset; }
    snapshot() {
      const v = this.value, now = this.now();
      const active = v && ['continuous', 'auction'].includes(v.market_state) && now <= Date.parse(v.session_close);
      return { value: v, error: this.error, busy: this.busy,
        canRefresh: !this.busy && !this.terminal && now >= this.allowed,
        delayed: Boolean(active && v.confirmed_at && now - Date.parse(v.confirmed_at) > (v.reconfirm_seconds ?? 90) * 1000),
        old: Boolean(active && v.market_state === 'continuous' && v.freshness !== 'previous_session' && ['quote', 'minute_bar'].includes(v.observation?.kind)
          && now - Date.parse(v.observation.price_time) > (v.old_price_seconds ?? 120) * 1000),
        closing: Boolean(v && ['continuous', 'auction'].includes(v.market_state) && !active) };
    }
    emit() { if (!this.dead) this.publish(this.snapshot()); }
    setVisible(visible) {
      if (this.dead || this.visible === visible) return;
      this.visible = visible; clearInterval(this.ticker);
      if (visible) {
        this.next = this.allowed; this.refresh();
        this.ticker = setInterval(() => {
          this.emit();
          if (this.next !== null && this.now() >= this.next) this.refresh();
        }, 1000);
      }
    }
    async refresh() {
      if (this.dead || !this.visible || this.busy || this.terminal || this.now() < this.allowed) return;
      this.busy = true; this.emit();
      const controller = new AbortController(); this.controller = controller;
      let timeout;
      try {
        const value = await Promise.race([this.request(controller.signal), new Promise((_, reject) => {
          controller.signal.addEventListener('abort', () => reject(new Error('cancelled')), { once: true });
          timeout = setTimeout(() => { controller.abort(); }, 15000);
        })]);
        if (this.dead) return;
        this.offset = Date.parse(value.evaluated_at) - Date.now();
        this.value = value; this.error = null; this.failures = 0;
        this.allowed = value.manual_after ? Date.parse(value.manual_after) : 0;
        this.next = value.next_refresh_at ? Date.parse(value.next_refresh_at) : null;
        this.terminal = value.refresh_state === 'unavailable' || ['provider_auth', 'provider_access'].includes(value.reason);
      } catch (error) {
        if (this.dead) return;
        if ([401, 403, 422].includes(error.status)) {
          this.value = null; this.terminal = true;
          this.error = error.status === 422 ? 'unsupported_market' : 'access_denied';
          if (error.status === 401) this.expired();
        } else {
          this.error = 'network_failure';
          this.allowed = this.now() + [60000, 120000, 300000][Math.min(this.failures++, 2)];
          this.next = this.allowed;
        }
      } finally { clearTimeout(timeout); this.busy = false; this.emit(); }
    }
    dispose() { this.dead = true; clearInterval(this.ticker); this.controller?.abort(); }
  }
  const messages = {
    not_configured: '본인 KIS 계정 설정 후 이용할 수 있습니다.',
    owner_not_configured: '현재가를 사용할 로컬 앱 계정을 설정해 주세요. 증권계좌는 필요하지 않습니다.',
    provider_not_supported: '현재가 공급자 설정을 확인해 주세요.',
    provider_access: '공급자가 접근을 허용하지 않아 자동 조회를 중단했습니다.',
    provider_pacing: '공급자 재조회 간격을 기다리는 중입니다.',
    market_metadata_unknown: '종목·시장·통화 근거를 확인할 수 없어 가격을 사용하지 않습니다.',
    calendar_unknown: '거래소 일정을 확인할 수 없어 자동 갱신을 중단했습니다.',
    unsupported_market: '현재는 국내 KRX 종목의 정규장 가격을 지원합니다.',
    access_denied: '현재가 조회 권한이 없습니다. 관심종목과 로그인 상태를 확인하세요.',
    provider_auth: '시세 계정 인증을 확인한 뒤 서버를 재시작해 주세요.',
    provider_limit: '공급자 요청 한도로 대기 중입니다.',
    no_regular_price: '조회 가능한 정규장 가격이 아직 없습니다.',
    network_failure: '조회 실패 · 연결을 확인한 뒤 자동으로 재시도합니다.',
  };
  function quoteStatus(s) {
    if (!s) return '종목을 선택해 주세요.';
    if (s.busy) return '갱신 중';
    const v = s.value, reason = s.error || v?.reason;
    if (reason) return messages[reason] || (v?.observation ? '조회 실패 · 마지막 정상 가격을 유지합니다.' : '가격 조회 실패 · 재시도를 기다립니다.');
    if (!v) return '가격 조회 대기';
    if (s.old) return '가격 기준이 오래됨';
    if (s.closing) return '정규장 종료 · 마감 후 자료 확인 대기';
    return { recent: '최근 정규장 가격', old: '가격 기준이 오래됨', previous_session: '이전 거래일 가격',
      auction: '마감 동시호가 시간 · 가격 변화 여부 미확인', closing_pending: '마감 후 자료 확인 대기',
      last_regular: '최근 정규장 일봉 · 확정 여부 미확인', unknown: '가격 상태 미확인' }[v.freshness] || '가격 상태 미확인';
  }
  function quoteTime(value) {
    return value ? new Date(value).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', hour12: false }) + ' KST' : '미확인';
  }
  function quoteAge(s) {
    return [s?.old && `가격 기준 ${s.value?.old_price_seconds ?? 120}초 초과 · 거래 없음·지연 원인 미확인`,
      s?.delayed && `정상 재확인 ${s.value?.reconfirm_seconds ?? 90}초 초과`].filter(Boolean).join(' / ');
  }
  function quoteBasis(p) {
    if (!p) return '';
    return p.kind === 'daily_close' ? `${p.session_date} 정규장 종가 자료 · 체결 시각 미확인`
      : `${p.kind === 'minute_bar' ? '1분봉 기준' : '공급자 시세 기준'} ${quoteTime(p.price_time)}`;
  }
  function quoteNote(v) {
    const source = v?.provider === 'naver' ? '네이버 공개 시세의 비공식 연동입니다. 실제 지연 시간은 보장되지 않습니다.'
      : '1분봉 가격은 실시간 체결가가 아닙니다.';
    const refresh = v ? `화면을 보는 동안 정규장 ${v.refresh_seconds ?? 30}초 간격으로 확인하며 공급자 대기를 우선합니다.`
      : '종목을 선택하면 공급자와 갱신 간격을 확인할 수 있습니다.';
    return `${refresh} ${v ? source : ''} 분석 기록은 변경하지 않으며 차액·수익률은 계산하지 않습니다.`;
  }
  globalThis.StockQuote = { QuoteSession, quoteStatus, quoteTime, quoteAge, quoteBasis, quoteNote };
})();
