// Run after verify_history_experience_browser.js on the isolated 18004 fixture.
async page => {
  const choose = async (control, value) => {
    await control.click()
    await page.locator(`[role="option"][data-value="${value}"]`).click()
  }
  const origin = 'http://127.0.0.1:18004', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (condition, message) => {if (!condition) throw new Error(message)}
  const get = async path => (await page.request.get(origin + path)).json()
  assert((await page.request.get(origin + '/__fixture')).status() === 200, 'Synthetic fixture required')
  await page.setViewportSize({width: 390, height: 1000})
  await page.goto(`${origin}/subjects/${work}`)
  await page.reload()
  await page.locator('.episode-tile, .login-panel').first().waitFor()
  if (await page.getByRole('button', {name: '登录', exact: true}).count()) {
    await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
    await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
    await page.getByRole('button', {name: '登录', exact: true}).click()
  }
  await page.getByRole('tab', {name: '观看历程', exact: true}).click()
  const before = await get(`/api/v1/works/${work}/viewings`)
  assert(before.items[0].run && [1, 2].includes(before.total), 'Expected the isolated ongoing-viewing fixture')
  // Removing a mistaken backfill collapses the remaining viewing into a flat timeline.
  if (before.total === 2) {
    await page.locator('.watch-completion').waitFor()
    assert(before.items[1].completion, 'Backfilled past viewing must precede the current one')
    assert((await page.locator('.watch-run-heading h3').allTextContents()).join('|') === '二刷正在看|一刷已看完', 'Numbers must exclude the baseline')
    await page.locator('.watch-completion summary').click()
    await page.locator('.watch-completion').getByRole('button', {name: '撤销误记', exact: true}).click()
    await page.locator('.watch-completion').getByRole('button', {name: '确认撤销', exact: true}).click()
  }
  await page.locator('.single-viewing-history').waitFor()
  assert(await page.locator('.watch-run-heading').count() === 0, 'A single viewing has no outer accordion or numbered heading')
  await page.locator('.single-viewing-history .timeline-date time').filter({hasText: '时间未知'}).waitFor()
  assert(await page.locator('.single-viewing-history .history-record-list > li > strong').filter({hasText: /^看完 第/}).count() === 10, 'All ten episode records remain available when same-date batches share one event')
  await page.locator('#watching').evaluate(el => el.scrollIntoView({block: 'start', behavior: 'instant'}))
  await page.screenshot({path: 'docs/ui-history-single-viewing-mobile.png'})
  const widths = []
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({width, height: 1000})
    const size = await page.evaluate(() => ({width: innerWidth, scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth}))
    assert(size.scroll <= size.client, 'Flat history must fit'); widths.push(size)
  }
  // A new backfill is another local viewing; it does not close the current run.
  await page.getByRole('button', {name: '补录', exact: true}).click()
  const dialog = page.locator('dialog[open]')
  await dialog.locator('.watch-time-field > summary').click()
  await choose(dialog.getByRole('combobox', {name: '时间精度', exact: true}), 'year')
  await dialog.getByRole('textbox', {name: '观看日期', exact: true}).fill('2010')
  await dialog.getByRole('button', {name: '记下这次观看', exact: true}).click()
  await dialog.waitFor({state: 'hidden'})
  await page.locator('.watch-completion').waitFor()
  assert((await get(`/api/v1/works/${work}/watching`)).current_run.id === before.items[0].run.id, 'Backfill must preserve the ongoing viewing')
  assert((await get(`/api/v1/works/${work}/viewings`)).total === 2, 'Retracted backfill must remain excluded')
  await choose(page.getByRole('combobox', {name: '《葬送的芙莉莲》观看状态', exact: true}), 'completed')
  await dialog.getByRole('button', {name: '确认看完', exact: true}).click()
  await dialog.waitFor({state: 'hidden'})
  assert((await get(`/api/v1/works/${work}/viewings`)).total === 2, 'Completing a run must not count it twice')
  await choose(page.getByRole('combobox', {name: '《葬送的芙莉莲》观看状态', exact: true}), 'watching')
  await dialog.getByRole('button', {name: '确认在看', exact: true}).click()
  await dialog.waitFor({state: 'hidden'})
  await page.waitForFunction(() => document.querySelector('.watch-run-heading h3')?.textContent === '三刷正在看')
  const headings = await page.locator('.watch-run-heading h3').allTextContents()
  assert(headings.join('|') === '三刷正在看|二刷已看完|一刷已看完', 'Local viewings must have simple consecutive labels')
  await page.setViewportSize({width: 390, height: 1000})
  await page.locator('#watching').evaluate(el => el.scrollIntoView({block: 'start', behavior: 'instant'}))
  await page.screenshot({path: 'docs/ui-history-local-viewings-mobile.png'})
  assert(!(await page.locator('.work-history').innerText()).includes('至少'), 'No lifetime estimates')
  return {passed: true, singleViewingFlat: true, knownAndUnknownVisible: true, backfillCounts: true, retractionCollapses: true, noTerminalDoubleCount: true, headings, widths}
}
