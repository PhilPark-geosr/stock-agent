import { chromium, expect, test } from '@playwright/test';
import { writeFile } from 'node:fs/promises';

const base = 'http://127.0.0.1:8765';
const androidEndpoint = process.env.STOCK_AGENT_ANDROID_CDP;

test('Yahoo live source fills one Samsung paper share on an isolated database', async ({ browser }, info) => {
  test.skip(process.env.PAPER_PRICE_MODE !== 'yahoo_delayed', 'requires live Yahoo and a Korean regular session');
  test.setTimeout(90_000);
  const android = androidEndpoint ? await chromium.connectOverCDP(androidEndpoint) : undefined;
  const context = android ? android.contexts()[0] : await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  try {
    await context.addCookies([{ name: 'stock_agent_e2e_login_as', value: 'member', url: base }]);
    await page.goto(base + '/login');
    const popup = page.waitForEvent('popup');
    await page.getByRole('button', { name: '카카오로 로그인' }).click();
    await (await popup).waitForURL(/\/auth\/kakao\/callback/);
    await page.waitForURL(/\/invite$/);
    const operator = await browser.newContext();
    try {
      const admin = await operator.newPage();
      await admin.goto(base + '/login');
      const adminPopup = admin.waitForEvent('popup');
      await admin.getByRole('button', { name: '카카오로 로그인' }).click();
      await (await adminPopup).waitForURL(/\/auth\/kakao\/callback/);
      await admin.waitForURL(/\/invite$/);
      await admin.goto(base + '/admin');
      await admin.getByRole('button', { name: '초대 코드 발급', exact: true }).click();
      await page.getByLabel('초대 코드', { exact: true }).fill((await admin.getByTestId('invitation-code').textContent())!.trim());
      await page.getByRole('button', { name: '초대 코드 등록' }).click();
      await page.waitForURL(/\/app$/);
    } finally {
      await operator.close();
    }

    const added = await page.request.post(base + '/watchlist', {
      headers: { Origin: base },
      data: { symbol: '005930.KS', security_id: 'test-005930.KS' },
    });
    expect(added.ok()).toBeTruthy();
    await page.goto(base + '/app/paper');
    await page.getByLabel('초기 가상 자금 (원)').fill('2000000');
    await page.getByRole('button', { name: '투자 연습 시작', exact: true }).click();
    const quoteResponse = page.waitForResponse(r => r.url().endsWith('/paper/quotes/005930.KS') && r.ok());
    await page.getByLabel('매수할 현재 관심 종목', { exact: true }).selectOption('005930.KS');
    const display = await (await quoteResponse).json();
    expect(display.mode).toBe('yahoo_delayed');
    expect(display.ok, JSON.stringify(display)).toBe(true);
    expect(display.quote).toMatchObject({ source: 'Yahoo Finance', halted: null });
    await expect(page.getByText(/Yahoo 지연 시세로 가상 체결/)).toBeVisible();
    await expect(page.getByText(/거래 상태 미확인/)).toBeVisible();
    await page.getByLabel('매매 수량').fill('1');
    const submit = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/executions'));
    await page.getByRole('button', { name: '가상 매수하기' }).click();
    const order = await (await submit).json();
    expect(order.ok, JSON.stringify(order)).toBe(true);
    expect(order.execution).toMatchObject({ symbol: '005930.KS', quantity: 1,
      price_source: 'Yahoo Finance', price_halted: null });
    const age = Date.parse(order.execution.executed_at) - Date.parse(order.execution.price_as_of);
    expect(age).toBeGreaterThan(0);
    expect(age).toBeLessThanOrEqual(1800000);
    await expect(page.getByRole('heading', { name: '가상 매수 완료' })).toBeVisible();
    await page.screenshot({ path: info.outputPath('yahoo-buy-complete.png'), fullPage: true });
    await page.reload();
    const practice = await (await page.request.get(base + '/paper/practices/' + order.practice_id)).json();
    expect(practice.view.positions).toEqual([expect.objectContaining({ symbol: '005930.KS', quantity: 1 })]);
    expect(Number(practice.view.cash)).toBe(2000000 - Number(order.execution.execution_price));
    expect(practice.executions).toEqual([{ side: 'buy', ...order.execution }]);
    await page.getByRole('button', { name: '기록', exact: true }).click();
    await expect(page.getByText(/Yahoo Finance · 지연 시세/)).toBeVisible();
    await page.screenshot({ path: info.outputPath('yahoo-buy-record.png'), fullPage: true });
    const evidence = info.outputPath('execution-evidence.json');
    await writeFile(evidence, JSON.stringify({
      device: android ? 'Android Chrome via USB' : 'Desktop Chrome',
      quote: display.quote, execution: order.execution, cash: practice.view.cash,
      holdings: practice.view.positions.map(({ symbol, quantity }: { symbol: string; quantity: number }) => ({ symbol, quantity })),
    }, null, 2));
    await info.attach('execution-evidence', { contentType: 'application/json', path: evidence });
  } finally {
    await page.close();
    if (!android) await context.close();
    else await android.close();
  }
});
