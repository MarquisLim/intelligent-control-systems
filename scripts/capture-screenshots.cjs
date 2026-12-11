const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium, expect } = require(process.env.PLAYWRIGHT_MODULE || 'playwright/test');

const root = path.resolve(__dirname, '..');
const step = page => page.getByRole('button', { name: 'Один шаг', exact: true }).click();
const clock = page => page.locator('.clock strong');
const section = (page, name) => page.getByText(name, { exact: true }).click();
const metric = (page, label) => page.locator('.metric').filter({ hasText: label }).locator('strong');

async function selectScenario(page, label) {
  await page.getByRole('combobox').first().click();
  await page.getByRole('option', { name: label, exact: true }).click();
  await expect(page.locator('.hero .context')).toContainText(label);
}

async function capture(page, project, name) {
  await expect(page.getByTestId('stException')).toHaveCount(0);
  await page.evaluate(() => {
    document.querySelector('[data-testid="stMain"]').scrollTop = 0;
    window.scrollTo(0, 0);
  });
  await page.evaluate(() => document.fonts.ready);
  const directory = path.join(root, project, 'screenshots');
  await fs.mkdir(directory, { recursive: true });
  await page.screenshot({ path: path.join(directory, name + '.png'), animations: 'disabled' });
}

async function verifyTimer(page, initial) {
  await expect(clock(page)).toHaveText(initial);
  await page.getByRole('button', { name: 'Запустить', exact: true }).click();
  await expect(clock(page)).not.toHaveText(initial, { timeout: 10000 });
  await page.getByRole('button', { name: 'Остановить', exact: true }).click();
  await expect(page.getByText('Модель на паузе', { exact: true })).toBeVisible();
  const stopped = await clock(page).innerText();
  await page.waitForTimeout(1200);
  await expect(clock(page)).toHaveText(stopped);
  await page.getByRole('button', { name: 'Сбросить', exact: true }).click();
  await expect(clock(page)).toHaveText(initial);
}

async function downloadCsv(page, label) {
  const [download] = await Promise.all([
    page.waitForEvent('download'), page.getByText(label, { exact: true }).click(),
  ]);
  return fs.readFile(await download.path());
}

async function verifyLiveExport(page, historyHeader, event) {
  await section(page, 'Графики и журнал');
  const history = await downloadCsv(page, 'Скачать историю модели');
  const events = await downloadCsv(page, 'Скачать журнал событий');
  assert.ok(history.toString('utf8').startsWith('\uFEFF' + historyHeader));
  assert.ok(events.toString('utf8').includes(event));
}

async function experiments(page, project) {
  await page.setViewportSize({ width: 1480, height: 1260 });
  await section(page, 'Эксперименты');
  await page.getByRole('button', { name: 'Выполнить эксперименты' }).click();
  await expect(page.locator('.report-table')).toBeVisible();
  await expect(page.locator('.js-plotly-plot')).toBeVisible();
  for (const [label, filename] of [['Скачать сводку экспериментов', 'summary.csv'],
                                    ['Скачать временные ряды', 'timeline.csv']]) {
    assert.deepEqual(await downloadCsv(page, label),
                     await fs.readFile(path.join(root, project, 'results', filename)));
  }
  await page.mouse.move(1120, 42);
  await capture(page, project, '05-experiments');
}

async function lighting(page) {
  const project = 'smart-lighting';
  await page.goto(process.env.LIGHTING_URL || 'http://127.0.0.1:8501');
  await expect(page.getByRole('heading', { name: 'Освещение университета', exact: true })).toBeVisible();
  await verifyTimer(page, '08:00');
  await capture(page, project, '01-overview');
  await section(page, 'Графики и журнал');
  await expect(page.getByText('Переключений пока нет.', { exact: false })).toBeVisible();
  await expect(page.locator('.js-plotly-plot')).toHaveCount(2);
  await capture(page, project, '02-initial');
  await section(page, 'Обзор');
  await step(page);
  await expect(clock(page)).toHaveText('08:05');
  await expect(page.locator('.room.lit').first()).toBeVisible();
  await capture(page, project, '03-automatic');
  await selectScenario(page, 'Вечерние занятия');
  await step(page);
  await expect(clock(page)).toHaveText('17:05');
  await expect(page.locator('.room.lit').first()).toBeVisible();
  await capture(page, project, '04-evening');
  await page.getByText('Ручной', { exact: true }).click();
  const room = page.locator('.room').first();
  const wasOn = /\blit\b/.test(await room.getAttribute('class'));
  await page.getByRole('button', { name: wasOn ? 'Выключить свет' : 'Включить свет', exact: true }).click();
  await expect(room).toContainText(wasOn ? 'Свет выключен' : 'Свет включён');
  await verifyLiveExport(page, 'Минута;Время;', 'Ручная команда');
  await experiments(page, project);
}

async function parking(page) {
  const project = 'smart-parking';
  await page.goto(process.env.PARKING_URL || 'http://127.0.0.1:8502');
  await expect(page.getByRole('heading', { name: 'Умная парковка', exact: true })).toBeVisible();
  await verifyTimer(page, '00 мин');
  await expect(page.locator('.bay')).toHaveCount(20);
  await capture(page, project, '01-overview');
  await section(page, 'Графики и журнал');
  await expect(page.getByText('Событий пока нет.', { exact: false })).toBeVisible();
  await expect(page.locator('.js-plotly-plot')).toHaveCount(2);
  await capture(page, project, '02-initial');
  await section(page, 'Обзор');
  for (let minute = 1; minute <= 4; minute++) {
    await step(page);
    await expect(clock(page)).toHaveText('0' + minute + ' мин');
  }
  await expect(page.locator('.lane')).toContainText('Выезд: открыт');
  await expect(metric(page, 'Обслужено')).toHaveText('1');
  await capture(page, project, '03-automatic');
  await selectScenario(page, 'Полностью заполненная парковка');
  for (let minute = 1; minute <= 5; minute++) {
    await step(page);
    await expect(clock(page)).toHaveText('0' + minute + ' мин');
  }
  await expect(page.locator('.board')).toContainText('Свободных мест нет');
  await expect(metric(page, 'В очереди')).not.toHaveText('0');
  await capture(page, project, '04-full');
  await selectScenario(page, 'Ручное управление');
  await page.getByRole('button', { name: 'Добавить автомобиль в очередь' }).click();
  await expect(metric(page, 'В очереди')).toHaveText('1');
  await page.getByRole('button', { name: 'Открыть въезд', exact: true }).click();
  await step(page);
  await expect(metric(page, 'Занято')).toHaveText('6');
  await page.getByRole('button', { name: 'Запросить выезд' }).click();
  await page.getByRole('button', { name: 'Открыть выезд', exact: true }).click();
  await step(page);
  await expect(metric(page, 'Занято')).toHaveText('5');
  await verifyLiveExport(page, 'Минута;Свободно;', 'освобождено место');
  await experiments(page, project);
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE || undefined });
  try {
    for (const run of [lighting, parking]) {
      const page = await browser.newPage({ viewport: { width: 1480, height: 940 }, deviceScaleFactor: 1, locale: 'ru-RU' });
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await run(page);
      assert.deepEqual(errors, []);
      await page.close();
      console.log(run.name + ': 5 скриншотов, основные действия и загрузка CSV проверены');
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
