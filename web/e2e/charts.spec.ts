import { test, expect } from '@playwright/test';

for (const viewport of [{ width: 390, height: 844 }, { width: 1280, height: 900 }]) {
  test(`watchlist chart navigation and canvas at ${viewport.width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize(viewport);
    const calls: string[] = [];
    let analysisRuns = 0;
    const items = [{ id: 1, symbol: 'MSFT', created_at: '' }, { id: 2, symbol: 'AAPL', created_at: '' }];
    await page.route('**/auth/web/session', route => route.fulfill({ json: { id: 'chart-member', login_provider: 'kakao', is_operator: false, has_beta_access: true } }));
    await page.route('**/watchlist', route => route.fulfill({ json: items }));
    await page.route('**/paper/practices', route => route.fulfill({ json: [] }));
    await page.route('**/paper/candidates', route => route.fulfill({ json: [] }));
    await page.route('**/alert-conditions', route => route.fulfill({ json: [] }));
    await page.route('**/notification-connections/kakao', route => route.fulfill({ json: { connected: false, connection_id: null } }));
    await page.route('**/stocks/*/analysis**', async route => {
      if (route.request().method() === 'POST') analysisRuns++;
      await route.fulfill({ json: [] });
    });
    await page.route('**/stocks/*/chart?**', async route => {
      const url = new URL(route.request().url());
      calls.push(url.pathname + url.search);
      const symbol = url.pathname.split('/')[2];
      const records = Array.from({ length: 30 }, (_, index) => ({ time: `2026-09-${String(index + 1).padStart(2, '0')}T00:00:00+09:00`, open: 100 + index, high: 105 + index, low: 98 + index, close: 102 + index, volume: 10000 + index * 500 }));
      await route.fulfill({ json: { symbol, period: url.searchParams.get('period'), interval: url.searchParams.get('interval'), records, source: 'yfinance', delayed: true, data_time: records.at(-1)!.time } });
    });
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('/app');
    await page.getByRole('button', { name: 'AAPL 선택' }).click();
    await page.getByRole('button', { name: '차트', exact: true }).click();
    await expect(page.getByRole('combobox', { name: '관심종목 선택' })).toHaveValue('AAPL');
    await expect(page.getByRole('img', { name: /AAPL 캔들 차트/ })).toBeVisible();
    await expect(page.locator('.price-chart canvas').first()).toBeVisible();
    await expect(page.locator('.chart-ohlc')).toContainText('2026-09-30 (거래일)');
    // The plot must contain colored candle/volume pixels, beyond grid and text.
    await expect.poll(() => page.locator('.price-chart canvas').evaluateAll(canvases => canvases.some(element => {
      const canvas = element as HTMLCanvasElement;
      const context = canvas.getContext('2d');
      if (!context) return false;
      const pixels = context.getImageData(0, 0, canvas.width, canvas.height).data;
      for (let offset = 0; offset < pixels.length; offset += 4) {
        if (pixels[offset] < 60 && pixels[offset + 1] > 100 && pixels[offset + 1] > pixels[offset + 2] + 10) return true;
      }
      return false;
    }))).toBe(true);
    await page.getByRole('button', { name: '1년', exact: true }).click();
    await page.getByLabel('봉 주기').selectOption('1wk');
    await expect.poll(() => calls.at(-1)).toBe('/stocks/AAPL/chart?period=1y&interval=1wk');
    await page.getByLabel('차트 유형').selectOption('line');
    await expect(page.getByRole('img', { name: /AAPL 선 차트/ })).toBeVisible();
    await page.getByRole('combobox', { name: '관심종목 선택' }).selectOption('MSFT');
    await expect(page.getByRole('img', { name: /MSFT 선 차트/ })).toBeVisible();
    await expect(page.getByText(/지연 시세/)).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.screenshot({ path: testInfo.outputPath(`chart-${viewport.width}.png`), fullPage: true });
    await page.getByRole('button', { name: 'AI 브리핑', exact: true }).click();
    await expect(page.getByRole('combobox', { name: '관심종목 선택' })).toHaveValue('MSFT');
    await page.getByRole('button', { name: '관심종목', exact: true }).click();
    await expect(page.getByRole('button', { name: 'MSFT 선택' }).locator('..')).toHaveClass('selected');
    expect(analysisRuns).toBe(0);
    expect(errors).toEqual([]);
  });
}
