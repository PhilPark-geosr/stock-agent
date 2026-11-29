(() => {
  function QuotePanel() {
    return `<section id="quote-panel" class="quote-panel" aria-label="현재가와 분석 가격 비교">
      <div class="quote-heading"><div><p class="eyebrow" id="quote-symbol">정규장 가격</p><h2>현재 조회 가격과 분석 기록</h2></div>
      <button id="quote-refresh" type="button" disabled>가격 새로고침</button></div>
      <div class="quote-grid"><article><h3>현재 조회 가격</h3><strong class="quote-price" id="quote-price">—</strong>
      <p id="quote-status" aria-live="polite">종목을 선택해 주세요.</p><p id="quote-age"></p><p id="quote-basis"></p><p id="quote-source"></p><small id="quote-confirmed"></small></article>
      <article><h3>선택한 분석 당시 가격</h3><strong class="quote-price" id="quote-analysis-price">—</strong>
      <p id="quote-analysis-basis"></p><p id="quote-analysis-time"></p><p id="quote-analysis-collected"></p>
      <small>통화·조정 방식·공급자: 저장 기록에 근거 없음</small></article></div>
      <p class="quote-note" id="quote-note">종목을 선택하면 공급자와 갱신 간격을 확인할 수 있습니다.</p></section>`;
  }
  function createQuotePanel({ backend }) {
    const { QuoteSession, quoteStatus, quoteTime } = window.StockQuote;
    const root = document.querySelector('#quote-panel');
    const button = root.querySelector('#quote-refresh');
    const text = (id, value) => { root.querySelector('#' + id).textContent = value; };
    let session = null, symbol = null, inView = false;
    function publish(s) {
      const p = s?.value?.observation;
      text('quote-price', p ? `${Number(p.price).toLocaleString('ko-KR')} ${p.currency}` : '—');
      text('quote-status', quoteStatus(s));
      text('quote-age', window.StockQuote.quoteAge(s));
      text('quote-basis', window.StockQuote.quoteBasis(p));
      text('quote-note', window.StockQuote.quoteNote(s?.value));
      text('quote-source', p ? `${p.source} · ${p.venue} · 확정 여부 미확인` : '');
      text('quote-confirmed', s?.value?.confirmed_at ? `정상 재확인 ${quoteTime(s.value.confirmed_at)}` : '');
      button.disabled = !s?.canRefresh;
    }
    const visibility = () => session?.setVisible(inView && !document.hidden);
    const observer = new IntersectionObserver(entries => { inView = entries[0]?.isIntersecting || false; visibility(); });
    observer.observe(root);
    document.addEventListener('visibilitychange', visibility);
    const refresh = () => session?.refresh();
    button.addEventListener('click', refresh);
    return {
      update(nextSymbol, analysis) {
        if (nextSymbol !== symbol) {
          session?.dispose(); session = null; symbol = nextSymbol; publish(null);
          text('quote-symbol', `정규장 가격 · ${symbol || '종목 미선택'}`);
          if (symbol) {
            const target = symbol;
            session = new QuoteSession({ request: async () => {
              const result = await backend.quote(target);
              if (result.status) throw Object.assign(new Error('quote request failed'), { status: result.status });
              return result.value;
            }, publish });
            visibility();
          }
        }
        const a = analysis?.symbol === symbol && analysis?.id != null ? analysis : null;
        const price = a?.supportLevels.latest_close;
        text('quote-analysis-price', typeof price === 'number' && Number.isFinite(price) ? price.toLocaleString('ko-KR') : '—');
        text('quote-analysis-basis', a ? window.StockAgent.basisLabel(a.chartBasis) : '저장된 분석을 선택하면 당시 가격이 표시됩니다.');
        text('quote-analysis-time', a ? `분석 기록 ${a.time}` : '');
        text('quote-analysis-collected', a ? `가격 수집 ${quoteTime(a.chartBasis?.collected_at)}` : '');
      },
      dispose() { session?.dispose(); observer.disconnect(); document.removeEventListener('visibilitychange', visibility); button.removeEventListener('click', refresh); },
    };
  }
  window.StockAgent = { ...window.StockAgent, QuotePanel, createQuotePanel };
})();
