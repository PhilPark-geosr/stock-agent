import { test, expect } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';

test.afterEach(async ({}, info) => {
  if (info.status !== 'passed') {
    const dir = resolve('..', 'artifacts/paper-trading/browser'); mkdirSync(dir, { recursive: true });
    writeFileSync(resolve(dir, 'result.json'), JSON.stringify({ kind: 'browser-emulation', result: info.status, errors: info.errors.map(e => e.message) }, null, 2));
  }
});

test('paper pilot uses real API/database through mobile screens', async ({ browser }, testInfo) => {
  test.setTimeout(120000);
  const evidence = resolve('..', 'artifacts/paper-trading/browser'); mkdirSync(evidence, { recursive: true });
  writeFileSync(resolve(evidence, 'result.json'), JSON.stringify({ kind: 'browser-emulation', result: 'running', started_at: new Date().toISOString() }, null, 2));
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, recordVideo: { dir: evidence, size: { width: 390, height: 844 } } });
  const page = await context.newPage(); const errors: string[] = []; page.on('pageerror', e => errors.push(e.message));
  // Brief presentation pauses make the requested recording readable; assertions do not rely on them.
  const shot = async (name: string) => { await page.screenshot({ path: resolve(evidence, name+'.png'), fullPage: true }); await page.waitForTimeout(650); };
  await context.addCookies([{ name:'stock_agent_e2e_login_as', value:'member', domain:'127.0.0.1', path:'/' }]);
  await page.goto('/login');
  const popup = page.waitForEvent('popup'); await page.getByRole('button',{name:'카카오로 로그인'}).click();
  await (await popup).waitForURL(/\/auth\/kakao\/callback/);
  await page.waitForURL(/\/(invite|app)$/);
  // Test login is real session exchange; grant beta via the existing operator flow.
  if (page.url().endsWith('/invite')) {
    const op = await browser.newContext(); const opPage = await op.newPage();
    await op.addCookies([{name:'stock_agent_e2e_login_as',value:'operator',domain:'127.0.0.1',path:'/'}]);
    await opPage.goto('/login'); const pp=opPage.waitForEvent('popup'); await opPage.getByRole('button',{name:'카카오로 로그인'}).click(); await (await pp).waitForURL(/callback/); await opPage.waitForURL(/invite/);
    await opPage.goto('/admin'); await opPage.getByRole('button',{name:'초대 코드 발급',exact:true}).click();
    const invitation=(await opPage.getByTestId('invitation-code').textContent())!.trim();
    await page.getByLabel('초대 코드',{exact:true}).fill(invitation); await page.getByRole('button',{name:'초대 코드 등록'}).click(); await page.waitForURL(/\/app$/); await op.close();
  }
  const add = await page.request.post('/watchlist', { data: { symbol:'005930.KS',security_id:'test-005930.KS' }, headers:{ Origin:'http://127.0.0.1:8765' } }); expect(add.ok()).toBeTruthy();
  await page.goto('/app/paper');
  await page.getByLabel('초기 가상 자금 (원)').fill('2000000'); await shot('01-start');
  await page.getByRole('button',{name:'투자 연습 시작',exact:true}).click();
  await expect(page.getByRole('heading',{name:'보유 종목 0'})).toBeVisible();
  // Only historical bars are stubbed here; paper state, quotes and execution use the real test API.
  await page.route('**/stocks/*/chart?**', route => route.fulfill({json:{symbol:'005930.KS',period:'3mo',interval:'1d',source:'yfinance',delayed:true,data_time:'2026-11-13T00:00:00+09:00',records:Array.from({length:10},(_,i)=>({time:`2026-11-${String(i+1).padStart(2,'0')}T00:00:00+09:00`,open:70000+i*100,high:72000+i*100,low:69000+i*100,close:71000+i*100,volume:10000}))}}));
  await page.getByRole('button',{name:'차트',exact:true}).click();
  await page.getByRole('combobox',{name:'관심종목 선택'}).selectOption('005930.KS');
  await expect(page.getByRole('img',{name:/005930.KS 캔들 차트/})).toBeVisible();
  await expect(page.getByText(/매매용 참고 가격 50,000원/)).toBeVisible();
  await shot('chart-to-trade');
  await page.getByRole('button',{name:'가상 매수',exact:true}).click();
  await expect(page.getByRole('heading',{name:'005930.KS · 가상 매수'})).toBeVisible();
  await expect(page.getByRole('heading',{name:'보유 종목 0'})).not.toBeVisible();
  await page.getByRole('link',{name:'이 종목 차트 보기'}).click();
  await expect(page.getByRole('combobox',{name:'관심종목 선택'})).toHaveValue('005930.KS');
  await page.getByRole('button',{name:'가상 매수',exact:true}).click();
  await page.getByLabel('매매 수량').fill('10'); await page.getByLabel('매매 이유',{exact:true}).fill('첫 판단을 기록'); await shot('02-buy');
  await page.getByRole('button',{name:'가상 매수하기',exact:true}).click();
  await expect(page.getByRole('heading',{name:'가상 매수 완료'})).toBeVisible(); await expect(page.getByText('1,500,000원',{exact:true})).toBeVisible(); await shot('03-bought');
  // Additional purchase, then partial sale: expected scenario from the plan.
  await page.request.post('/__test/paper-price',{data:{price:'60000'}});
  await page.getByLabel('매수할 현재 관심 종목',{exact:true}).selectOption('005930.KS'); await page.getByLabel('매매 수량').fill('10');
  await page.getByRole('button',{name:'가상 매수하기',exact:true}).click(); await expect(page.getByText('900,000원',{exact:true})).toBeVisible();
  await page.request.post('/__test/paper-price',{data:{price:'70000'}});
  await page.getByRole('button',{name:'차트',exact:true}).click();
  await expect(page.getByRole('combobox',{name:'관심종목 선택'})).toHaveValue('005930.KS');
  await expect(page.getByText(/보유 20주 · 사용 가능 현금/)).toBeVisible();
  await page.getByRole('button',{name:'가상 매도',exact:true}).click();
  await expect(page.getByRole('heading',{name:'005930.KS · 가상 매도'})).toBeVisible();
  await page.getByLabel('매매 수량').fill('5'); await shot('04-sell');
  await page.getByRole('button',{name:'가상 매도하기',exact:true}).click(); await expect(page.getByText('1,250,000원',{exact:true})).toBeVisible(); await expect(page.getByText('75,000원',{exact:true})).toBeVisible(); await shot('05-portfolio');
  await page.getByRole('button',{name:'기록',exact:true}).click(); await expect(page.getByText('이유: 첫 판단을 기록')).toBeVisible(); await shot('06-records');
  await page.getByRole('button',{name:'현황',exact:true}).click();
  await page.getByLabel('매수할 현재 관심 종목',{exact:true}).selectOption('005930.KS'); await page.getByLabel('매매 수량').fill('999');
  await page.getByRole('button',{name:'가상 매수하기',exact:true}).click(); await expect(page.getByRole('alert')).toContainText('현금이 부족'); await shot('cash-short');
  // Unknown completion: server commits, browser deliberately loses the response.
  await page.getByLabel('매수할 현재 관심 종목',{exact:true}).selectOption('005930.KS'); await page.getByLabel('매매 수량').fill('1');
  await page.route('**/paper/practices/*/executions',async route=>{await route.fetch();await route.abort('failed')},{times:1});
  await page.getByRole('button',{name:'가상 매수하기',exact:true}).click(); await expect(page.getByRole('heading',{name:'완료 여부 미확인'})).toBeVisible(); await shot('07-unknown');
  await page.getByRole('button',{name:'연결·현황 다시 확인'}).click(); await expect(page.getByRole('heading',{name:'완료 여부 미확인'})).not.toBeVisible();
  // Failed price keeps assets, including all-failed portfolio.
  await page.request.post('/__test/paper-price',{data:{fail:true}}); await page.getByRole('button',{name:'연결·현황 다시 확인'}).click(); await expect(page.getByText('계산 불가',{exact:true}).first()).toBeVisible(); await shot('08-price-failure');
  await page.request.post('/__test/paper-price',{data:{age:61}}); await page.getByLabel('매수할 현재 관심 종목',{exact:true}).selectOption('005930.KS'); await page.getByLabel('매매 수량').fill('1');
  await expect(page.getByRole('button',{name:'가상 매수하기',exact:true})).toBeDisabled(); await expect(page.getByText('매매·평가에 사용하기에는 오래된 가격입니다.').first()).toBeVisible(); await shot('stale-price');
  await page.getByLabel('매수할 현재 관심 종목',{exact:true}).selectOption('');
  await page.request.post('/__test/paper-price',{data:{price:'70000'}}); await page.getByRole('button',{name:'연결·현황 다시 확인'}).click();
  await page.evaluate(async()=>{await navigator.serviceWorker.ready}); await page.waitForFunction(()=>!!navigator.serviceWorker.controller);
  await context.setOffline(true); await expect(page.getByText(/PC 연결 불가 ·/)).toBeVisible(); await page.reload(); await expect(page.getByText(/PC 연결 불가 ·/)).toBeVisible(); await expect(page.getByRole('button',{name:'새 연습',exact:true})).toBeDisabled(); await shot('09-offline-reload');
  await context.setOffline(false); await page.getByRole('button',{name:'연결·현황 다시 확인'}).click(); await expect(page.getByRole('button',{name:'새 연습',exact:true})).toBeEnabled();
  await page.request.delete('/watchlist/005930.KS',{headers:{Origin:'http://127.0.0.1:8765'}}); await page.getByRole('button',{name:'연결·현황 다시 확인'}).click();
  await expect(page.getByLabel('매수할 현재 관심 종목',{exact:true}).locator('option[value="005930.KS"]')).toHaveCount(0);
  await expect(page.getByLabel('매수할 현재 관심 종목',{exact:true}).locator('option:not([value=""]):enabled')).toHaveCount(0);
  await page.getByRole('button',{name:'가상 매도 005930.KS'}).click(); await page.getByLabel('매매 수량').fill('1'); await page.getByRole('button',{name:'가상 매도하기',exact:true}).click(); await expect(page.getByRole('heading',{name:'가상 매도 완료'})).toBeVisible(); await shot('removed-holding');
  await page.getByRole('button',{name:'새 연습',exact:true}).click(); await page.getByLabel('초기 가상 자금 (원)').fill('1000000'); await page.getByRole('button',{name:'기존 연습 종료하고 시작'}).click(); await expect(page.getByRole('heading',{name:'보유 종목 0'})).toBeVisible();
  const options=await page.locator('.pt-select select').first().locator('option').all(); const ended=await options[0].getAttribute('value');
  await page.locator('.pt-select select').first().selectOption(ended!); await expect(page.getByText(/종료 당시 결과 고정/)).toBeVisible(); await shot('10-ended');
  await expect(page.getByRole('heading',{name:'투자 연습을 시작했어요'})).not.toBeVisible();
  for(const width of [320,412,1024]) { await page.setViewportSize({width,height:900}); expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy(); await shot('width-'+width); }
  await page.getByRole('button',{name:'밝은 화면'}).click(); await shot('light-theme');
  for(const width of [320,390,412]) { await page.setViewportSize({width,height:900}); expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy(); await shot('light-width-'+width); }
  const cachedOwners = await page.evaluate(() => new Promise<IDBValidKey[]>((resolve, reject) => { const r=indexedDB.open('stock-agent-paper-v1');r.onsuccess=()=>{const db=r.result;const q=db.transaction('accounts').objectStore('accounts').getAllKeys();q.onsuccess=()=>{resolve(q.result);db.close()};q.onerror=()=>reject(q.error)};r.onerror=()=>reject(r.error) }));
  expect(cachedOwners).toEqual(['browser-test-member']);
  await page.goto('/app'); await page.getByRole('button',{name:'로그아웃',exact:true}).click(); await page.waitForURL(/\/login$/);
  expect(await page.evaluate(()=>localStorage.getItem('stock-agent-offline-session'))).toBeNull();
  const cleared = await page.evaluate(() => new Promise<IDBValidKey[]>((resolve, reject) => { const r=indexedDB.open('stock-agent-paper-v1');r.onsuccess=()=>{const db=r.result;const q=db.transaction('accounts').objectStore('accounts').getAllKeys();q.onsuccess=()=>{resolve(q.result);db.close()};q.onerror=()=>reject(q.error)};r.onerror=()=>reject(r.error) }));
  expect(cleared).toEqual([]);
  expect(errors).toEqual([]);
  const video = page.video(); await context.close();
  writeFileSync(resolve(evidence,'result.json'),JSON.stringify({kind:'browser-emulation',device:'Chrome 390×844 (not Android hardware)',result:'passed',video:video?await video.path():null,consoleErrors:errors},null,2));
});
