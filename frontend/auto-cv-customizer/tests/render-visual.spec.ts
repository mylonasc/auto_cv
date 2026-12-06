import { test, expect, type APIRequestContext, type Page, type TestInfo } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { readFileSync, writeFileSync } from 'node:fs';
import type { CVJobResponse } from '../src/types/api.generated';

/** Opt-in visual E2E: real Studio preview/report compiles through the backend.
 * The config owns a backend on :8019 and its temporary data root. No normal
 * backend, models, fake PDFs or API mocks. Never runs under `test:cv`.
 */

const CANDIDATE = 'charilaos_mylonas';

test.beforeEach(async ({ page }) => {
  await page.route(/^https?:/, route => {
    expect(new URL(route.request().url()).origin).toBe('http://127.0.0.1:5189');
    return route.continue();
  });
});

async function inspectPDF(page: Page, pdf: Buffer, name: string, testInfo: TestInfo) {
  const path = testInfo.outputPath(`${name}.pdf`);
  writeFileSync(path, pdf);
  await testInfo.attach(name, { path, contentType: 'application/pdf' });
  const xml = execFileSync('pdftotext', ['-bbox', path, '-'], { encoding: 'utf8', timeout: 30000 });
  const boundary = await page.evaluate(xml => {
    const doc = new DOMParser().parseFromString(xml, 'application/xml');
    const pages = Array.from(doc.getElementsByTagName('page'));
    const words = pages.flatMap((element, page) => Array.from(element.getElementsByTagName('word')).map(word => ({
      page, text: word.textContent, top: Number(word.getAttribute('yMin')), bottom: Number(word.getAttribute('yMax')),
    })));
    const advisor = words.find(word => word.text === 'Hiptmair');
    const heading = words.find(word => word.text === 'Technical');
    if (!advisor || !heading) throw new Error('Education/Technical Strengths boundary missing from PDF');
    return { pages: pages.length, advisor, heading, gap: heading.top - advisor.bottom };
  }, xml);
  await testInfo.attach(`${name}-boundary`, { body: JSON.stringify(boundary, null, 2), contentType: 'application/json' });

  // Inspect actual PDF pixels in Chromium rather than relying on the iframe's
  // presence or TeX's successful exit code. Keep screenshots on failure too.
  const review = await page.context().newPage();
  try {
    for (const index of new Set([boundary.advisor.page, boundary.heading.page])) {
      const image = testInfo.outputPath(`${name}-page-${index + 1}`);
      execFileSync('pdftoppm', ['-f', String(index + 1), '-singlefile', '-scale-to', '1400',
        '-png', path, image], { timeout: 30000 });
      const base64 = readFileSync(`${image}.png`).toString('base64');
      await review.setViewportSize({ width: 1100, height: 900 });
      await review.setContent(`<body style="margin:0"><img alt="Rendered PDF page" src="data:image/png;base64,${base64}"></body>`);
      await expect(review.getByRole('img')).toBeVisible();
      await review.getByRole('img').evaluate(async image => { await (image as HTMLImageElement).decode(); });
      const screenshot = testInfo.outputPath(`${name}-browser-page-${index + 1}.png`);
      await review.screenshot({ path: screenshot, fullPage: true });
      await testInfo.attach(`${name}-browser-page-${index + 1}`, { path: screenshot, contentType: 'image/png' });
    }
  } finally { await review.close(); }
  expect(boundary.heading.page, 'Skills must not precede the final education line').toBeGreaterThanOrEqual(boundary.advisor.page);
  if (boundary.heading.page === boundary.advisor.page) {
    expect(boundary.gap, 'Technical Strengths must clear the advisor line by at least 6pt').toBeGreaterThanOrEqual(6);
  }
  return boundary;
}

function seedCV(starter: string) {
  return {
    schema_version: 1,
    content_format: 'latex',
    document: null,
    candidate: { candidate_id: CANDIDATE, full_name: 'Visual Check', profile: {} },
    personal_statement: 'Synthetic statement for visual review.',
    alternative_statements: [],
    experience_sections: [{
      company: 'Acme Corp', position: 'Senior Engineer', duration: '2020 -- 2024',
      text_items: ['Led Python delivery across a multi-team programme with a deliberately long bullet that wraps across the row to expose indentation, wrapping and overflow behaviour.'],
    }],
    cv_template: { template_id: starter, template_path: null, revision: null, experience_section_title: 'Work Experience' },
    motivation_letter_template: { template_id: 'default_motivation_letter', template_path: null },
  };
}

async function seedMaster(request: APIRequestContext, starter: string) {
  const url = `/api/v1/cv-data/${CANDIDATE}/versions/master`;
  const existing = await request.get(url);
  if (existing.status() === 404) {
    expect(await (await request.post(url, { data: seedCV(starter) })).json()).toBeDefined();
  } else {
    expect((await request.put(url, { data: seedCV(starter) })).status()).toBe(200);
  }
}

async function openStudio(page: Page) {
  await page.goto('/');
  await page.getByRole('button', { name: 'Template Studio', exact: true }).last().click();
  await expect(page.getByRole('heading', { name: 'Template Studio' })).toBeVisible();
}

async function loadStarter(page: Page, starter: string) {
  await page.getByLabel('Starter template', { exact: true }).selectOption(starter);
  await page.getByRole('button', { name: 'Load / import draft' }).click();
  await expect(page.getByText('CV: unsaved · Template: unsaved')).toBeVisible({ timeout: 60000 });
}

async function attachPDF(page: Page, request: APIRequestContext, testInfo: TestInfo, starter: string) {
  const imported = await request.post('/api/v1/template-studio/import', {
    data: { cv: seedCV(starter), template_id: `visual-${starter}`, name: `Visual ${starter}`, source_template: starter },
  });
  expect(imported.status()).toBe(200);
  const draft = await imported.json();
  const preview = await request.post('/api/v1/template-studio/preview', { data: draft, timeout: 90000 });
  expect(preview.status()).toBe(200);
  const pdf = await preview.body();
  expect(pdf.subarray(0, 5).toString()).toBe('%PDF-');
  if (starter === 'template2') await inspectPDF(page, pdf, `studio-${starter}`, testInfo);
  else await testInfo.attach(`studio-${starter}.pdf`, { body: pdf, contentType: 'application/pdf' });
}

for (const starter of ['template2', 'default_cv']) {
  test(`Studio visual: ${starter} previews, reports zero overlaps and saves a review PDF`, async ({ page, request }, testInfo) => {
    await seedMaster(request, starter);
    await openStudio(page);
    await expect(page.getByLabel('Starter template', { exact: true })).toContainText('template2');
    await expect(page.getByLabel('Starter template', { exact: true })).toContainText('default_cv');
    await loadStarter(page, starter);
    await page.getByRole('button', { name: 'Preview PDF', exact: true }).click();
    await expect(page.getByTitle('Studio PDF preview', { exact: true }))
      .toHaveAttribute('src', /^blob:/, { timeout: 90000 });
    await page.getByRole('button', { name: 'Check layout quality', exact: true }).click();
    const status = page.getByRole('status').filter({ hasText: 'Layout quality' });
    await expect(status).toContainText('0 overlaps', { timeout: 90000 });
    await expect(status).toContainText('0 outside page');
    await attachPDF(page, request, testInfo, starter);
  });
}

for (const length of ['short', 'multipage']) {
  test(`Workflow visual: dense legacy ${length} render clears Education before Technical Strengths`, async ({ page, request }, testInfo) => {
    await page.goto('/');
    await page.getByRole('button', { name: 'History', exact: true }).click();
    await page.locator('tr').filter({ hasText: `Visual layout: template2 ${length}` })
      .getByRole('button', { name: 'View Results' }).click();
    await page.getByRole('button', { name: 'Edit Result Working Copy' }).click();
    await expect(page.getByLabel('Working copy personal statement')).toHaveValue('Synthetic statement for render-quality review.');
    const rendered = page.waitForResponse(response => response.url().endsWith('/render') && response.request().method() === 'POST');
    await page.getByRole('button', { name: 'Render CV from Working Copy', exact: true }).click();
    const response = await rendered;
    expect(response.status()).toBe(200);
    const job = await response.json() as CVJobResponse;
    expect(job.cv_snapshot?.document).toBeNull(); // Exercise the legacy path, not a Studio import.
    const artifact = job.result?.artifacts.find(item => item.kind === 'pdf');
    expect(artifact).toBeDefined();
    const url = `/api/v1/cv-jobs/${job.id}/artifacts/${artifact!.id}?inline=1`;
    const preview = page.waitForResponse(response => response.url().includes(`/artifacts/${artifact!.id}`));
    await page.getByRole('dialog', { name: 'Export & Download', exact: true })
      .getByRole('button', { name: 'Preview', exact: true }).last().click();
    expect((await preview).status()).toBe(200);
    await expect(page.getByTitle(artifact!.filename, { exact: true })).toHaveAttribute('src', url);
    const pdf = await request.get(url);
    expect(pdf.status()).toBe(200);
    const boundary = await inspectPDF(page, await pdf.body(), `legacy-${length}`, testInfo);
    if (length === 'multipage') expect(boundary.pages).toBeGreaterThanOrEqual(2);
  });
}
