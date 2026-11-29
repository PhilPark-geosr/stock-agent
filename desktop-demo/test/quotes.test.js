const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

function application(backend) {
  const status = {};
  const context = vm.createContext({ window: {}, Date, Intl, console,
    document: { querySelector: () => status } });
  for (const file of ['state/app-state.js', 'controllers/analysis-controller.js']) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../src', file), 'utf8'), context);
  }
  const app = context.window.StockAgent;
  app.state.selectedSymbol = '005930.KS';
  return { app, controller: app.createAnalysisController({ backend,
    renderScreen() {}, showToast() {}, showDialog() {}, showView() {} }) };
}
test('viewing a quote with no history does not call the generating latest-analysis endpoint', async () => {
  const { app, controller } = application({ analysisHistory: async () => [],
    latestAnalysis() { assert.fail('must not generate AI'); }, runAnalysis() { assert.fail('must not generate AI'); } });
  await controller.loadSelectedAnalysis();
  assert.equal(app.state.selectedAnalysis.id, null);
  assert.equal(app.state.analysisHistory.length, 0);
});
test('initial analysis comparison uses the saved detail ID', async () => {
  const { app, controller } = application({ analysisHistory: async () => [{ id: 7 }],
    analysisById: async (symbol, id) => ({ id, symbol, support_levels: { latest_close: 71000 } }),
    latestAnalysis() { assert.fail('must not call latest'); } });
  await controller.loadSelectedAnalysis();
  assert.equal(app.state.selectedAnalysis.id, 7);
  assert.equal(app.state.selectedAnalysis.supportLevels.latest_close, 71000);
});
test('main-process requester preserves status so quote IPC can revoke stale display', async () => {
  const { createAuthenticatedRequester } = require('../lib/auth-session');
  const request = createAuthenticatedRequester({ getToken: () => 'test', clearToken() {}, onExpired() {},
    fetchImpl: async () => ({ ok: false, status: 403, text: async () => JSON.stringify({ detail: 'denied' }) }) });
  await assert.rejects(request('https://test.invalid/stocks/005930.KS/quote'), error => error.status === 403);
});
