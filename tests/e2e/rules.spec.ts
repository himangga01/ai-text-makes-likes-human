import { expect, test } from '@playwright/test';
import { FALLBACK_MODEL_OPTIONS } from '../../src/engine/model-policy.js';

const healthy = { status: 'ready', modelOptions: FALLBACK_MODEL_OPTIONS, checkedAt: '2026-12-31T00:00:00Z', providers: {
  codex: { ready: true, installed: true, authenticated: true, message: 'Codex 사용 가능' },
  claude: { ready: true, installed: true, authenticated: true, message: 'Claude 사용 가능' } } };
const events = (extra: object[] = []) => [...extra, { type: 'result-start' }, { type: 'result-delta', text: '본사는 솔루션을 고른다.' },
  { type: 'done', sourceChars: 5, outputChars: 5, chunks: 1, elapsedMs: 1 }].map(item => JSON.stringify(item)).join('\n') + '\n';

test('kept and banned words go with the text and the places that stay are listed beside the result', async ({ page }) => {
  await page.route('**/api/health', route => route.fulfill({ json: { ...healthy, rulesAvailable: true } }));
  let sent: { type: string | undefined; body: string | null } | undefined;
  await page.route('**/api/transform*', async route => {
    sent = { type: route.request().headers()['content-type'], body: route.request().postData() };
    await route.fulfill({ contentType: 'application/x-ndjson', body: events([{ type: 'rules-report', applied: { keep: 1, ban: 1, contract: 'local', range: 'spelling', strict: true },
      left: [{ term: '솔루션', use: '해결책', sentence: '본사는 솔루션을 고른다.' }], leftTotal: 1,
      basis: [{ term: '지체상금', expected: '지연배상금', sentence: '지체상금을 낸다.' }], basisTotal: 1, plain: [], plainTotal: 0, ending: [], endingTotal: 0, style: [], styleTotal: 0 }]) });
  });
  await page.goto('/');
  await page.locator('#rules-controls summary').click();
  await page.locator('#rules-keep').fill('본사');
  await page.locator('#rules-ban').fill('솔루션 → 해결책');
  await page.locator('#rules-type').selectOption('contract-local');
  await expect(page.locator('#rules-range')).toHaveValue('spelling');
  await expect(page.locator('#rules-range')).toBeDisabled();
  await page.locator('#source-text').fill('본사는 솔루션을 고른다.');
  await page.locator('#transform-button').click();
  await expect(page.locator('#rules-report')).toBeVisible();
  await expect(page.locator('#rules-report')).toContainText('남은 금지어 1곳');
  await expect(page.locator('#rules-report')).toContainText('솔루션 → 해결책');
  await expect(page.locator('#rules-report')).toContainText('지체상금 → 지연배상금');
  await expect(page.locator('#result-text')).toHaveValue('본사는 솔루션을 고른다.');
  expect(sent!.type).toContain('application/json');
  expect(JSON.parse(sent!.body!)).toEqual({ text: '본사는 솔루션을 고른다.',
    rules: { keep: ['본사'], ban: [{ term: '솔루션', use: '해결책' }], contract: 'local', range: 'spelling', strict: true } });
  // The words stay on this device for the next visit.
  await page.reload();
  await expect(page.locator('#rules-keep')).toHaveValue('본사');
  await expect(page.locator('#rules-type')).toHaveValue('contract-local');
});

test('the kind of text, the range and the ending go with the text', async ({ page }) => {
  await page.route('**/api/health', route => route.fulfill({ json: { ...healthy, rulesAvailable: true } }));
  let body: string | null = null;
  await page.route('**/api/transform*', async route => { body = route.request().postData(); await route.fulfill({ contentType: 'application/x-ndjson', body: events() }); });
  await page.goto('/');
  await page.locator('#rules-controls summary').click();
  await page.locator('#rules-type').selectOption('report');
  await expect(page.locator('#rules-range option').first()).toHaveText('표현까지(추천)');
  await page.locator('#rules-range').selectOption('spelling');
  await page.locator('#rules-ending').selectOption('haera');
  await expect(page.locator('#rules-summary')).toHaveText('보고서·제안서 · 맞춤법만 · 끝맺음 ~한다');
  await page.locator('#source-text').fill('본사는 솔루션을 고른다.');
  await page.locator('#transform-button').click();
  await expect(page.locator('#status-chip')).toContainText('완료');
  expect(JSON.parse(body!).rules).toEqual({ keep: [], ban: [], documentType: 'report', range: 'spelling', ending: 'haera', strict: true });
});

test('a portal that cannot apply rules hides the form and sends plain text', async ({ page }) => {
  await page.route('**/api/health', route => route.fulfill({ json: healthy }));
  let type: string | undefined;
  await page.route('**/api/transform*', async route => { type = route.request().headers()['content-type']; await route.fulfill({ contentType: 'application/x-ndjson', body: events() }); });
  await page.goto('/');
  await page.evaluate(() => localStorage.setItem('humanize-rules', JSON.stringify({ keep: '본사', ban: '', contract: '', strict: true })));
  await page.reload();
  await page.locator('#source-text').fill('본사는 솔루션을 고른다.');
  await expect(page.locator('#rules-controls')).toBeHidden();
  await page.locator('#transform-button').click();
  await expect(page.locator('#status-chip')).toContainText('완료');
  expect(type).toContain('text/plain');
});
