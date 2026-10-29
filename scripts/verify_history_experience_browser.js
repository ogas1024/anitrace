// Current UX acceptance. Run against an isolated ui_history_fixture.py --port 18004.
// Does not use the user's experience instance on 18003.
async (page) => {
  const choose = async (control, value) => {
    await control.click()
    await page.locator(`[role="option"][data-value="${value}"]`).click()
  }
  const origin = 'http://127.0.0.1:18004', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  const get = async path => (await page.request.get(origin + path)).json()
  assert((await page.request.get(origin + '/__fixture')).status() === 200, 'Synthetic fixture required')
  await page.unrouteAll({behavior: 'wait'})
  await page.setViewportSize({width: 1440, height: 1000})
  await page.goto(`${origin}/subjects/${work}`)
  await page.reload()
  await page.locator('.episode-tile, .login-panel').first().waitFor()
  if (await page.getByRole('button', {name: '登录', exact: true}).count()) {
    await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
    await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
    await page.getByRole('button', {name: '登录', exact: true}).click()
  }
  const dialog = () => page.getByRole('dialog')
  await page.locator('.episode-tile').first().waitFor()
  if ((await get(`/api/v1/works/${work}/watching`)).current_run) {
    await choose(page.getByRole('combobox', {name: '《葬送的芙莉莲》观看状态', exact: true}), 'completed')
    await dialog().getByRole('button', {name: '确认看完', exact: true}).click()
    await dialog().waitFor({state: 'hidden'})
  }
  await choose(page.getByRole('combobox', {name: '《葬送的芙莉莲》观看状态', exact: true}), 'watching')
  assert(await dialog().locator('input:visible, select:visible').count() === 0, 'Starting a run must not require form inputs')
  await dialog().getByRole('button', {name: '确认在看', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  const run = (await get(`/api/v1/works/${work}/watching`)).current_run.id
  const tile = number => page.locator('.episode-tile').filter({has: page.locator('.episode-tile-number', {hasText: new RegExp(`^${number}$`)})})
  await tile('03').click()
  assert(await dialog().locator('input:visible, select:visible').count() === 0, 'A normal episode action must not expose a form')
  await dialog().getByRole('button', {name: '看完这集', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  assert((await tile('03').innerText()).includes('本轮已记录'), 'Episode fact must persist')
  const totalBefore = (await get(`/api/v1/timeline?work_id=${work}`)).total
  await tile('8.5').click()
  await dialog().getByRole('button', {name: '已经看到这里', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  assert((await get(`/api/v1/timeline?work_id=${work}`)).total === totalBefore + 8, 'Cumulative progress dates the eight missing chapters without duplicating the existing one')
  const episodes = await get(`/api/v1/works/${work}/episodes`)
  assert(episodes.items.filter(ep => ep.episode_type === 0 && ep.sort <= 8.5).every(ep => ep.run_completed && ep.episode_status === 'completed'), 'Cumulative progress includes all earlier regular chapters')
  assert(!episodes.items.find(ep => ep.sort === 9 && ep.episode_type === 0).run_completed, 'Cumulative progress preserves later chapters')
  assert(!episodes.items.find(ep => ep.episode_type === 1).run_completed, 'Cumulative progress excludes specials')
  assert((await get(`/api/v1/works/${work}/watching`)).current_run.id === run, 'Episode actions must not create another run')
  // A local-only failed request is recovered with the exact original key, once.
  await tile('10').click()
  await dialog().locator('.quick-options > summary').click()
  await dialog().getByRole('checkbox', {name: '同步所标记集数的 Bangumi 已看状态'}).uncheck()
  let writes = 0
  await page.route('**/watch-records', route => {writes++; return route.fulfill({status: 503, contentType: 'application/json', body: JSON.stringify({error: {message: '合成保存失败'}})})})
  await dialog().getByRole('button', {name: '看完这集', exact: true}).click()
  await dialog().getByRole('alert').first().waitFor()
  assert(writes === 1, 'No automatic write retries')
  await page.unroute('**/watch-records')
  await dialog().getByRole('button', {name: '确认本地保存（同一请求）', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  const recovered = (await get(`/api/v1/works/${work}/episodes`)).items.find(ep => ep.episode_type === 0 && ep.sort === 10)
  assert(recovered.run_completed && recovered.completed_records.length === 1, 'Recovery closes the panel with exactly one saved record')
  // Backfill starts independent and unknown; it never silently completes this active run.
  await page.getByRole('tab', {name: '观看历程', exact: true}).click()
  await page.locator('.single-viewing-history').waitFor()
  assert(await page.locator('.watch-run-heading').count() === 0, 'One viewing must show a flat timeline')
  assert(!(await page.locator('.work-history').innerText()).includes('至少'), 'A baseline must not estimate lifetime counts')
  await page.getByRole('button', {name: '补录', exact: true}).click()
  assert((await dialog().locator('.watch-time-field > summary').innerText()).includes('时间未知'), 'Backfill must not invent today')
  await dialog().locator('.history-assignment > summary').click()
  assert(await dialog().getByRole('combobox', {name: '所属轮次', exact: true}).getAttribute('data-value') === '', 'Backfill must not inherit the current run')
  await dialog().locator('.watch-time-field > summary').click()
  await choose(dialog().getByRole('combobox', {name: '时间精度', exact: true}), 'year')
  await dialog().getByRole('textbox', {name: '观看日期', exact: true}).fill('2018')
  await page.keyboard.press('Escape')
  await page.getByRole('button', {name: '补录', exact: true}).click()
  assert(await dialog().getByRole('textbox', {name: '观看日期', exact: true}).inputValue() === '2018', 'Advanced draft must survive Escape')
  await dialog().getByRole('button', {name: '记下这次观看', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  assert((await get(`/api/v1/works/${work}/watching`)).current_run.id === run, 'Backfill must preserve the active run')
  // The history tab must be local; hidden episode UI cannot trigger a provider refresh.
  const before = await get('/__fixture')
  await page.getByRole('link', {name: '观看记录', exact: true}).first().click()
  await page.locator('.timeline-event').first().waitFor()
  const after = await get('/__fixture')
  assert(after.upstream_requests === before.upstream_requests, 'Global timeline and calendar must be local')
  assert(await page.locator('.history-record-list:visible').count() === 0, 'Per-record edit controls must be secondary')
  const activity = page.locator('.calendar-grid .has-activity').first()
  if (await activity.count()) {
    const date = (await activity.getAttribute('aria-label')).slice(0, 10)
    await activity.click()
    await page.waitForURL(`**/history?date=${date}`)
    await page.getByRole('button', {name: '清除筛选', exact: true}).click()
  }
  const widths = []
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({width, height: 900})
    const size = await page.evaluate(() => ({width: innerWidth, scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth}))
    assert(size.scroll <= size.client, 'Timeline must fit viewport'); widths.push(size)
  }
  await page.getByRole('button', {name: '展开观看日历', exact: true}).click()
  assert(await page.getByRole('region', {name: '观看日历', exact: true}).isVisible(), 'Mobile calendar must open')
  return {passed: true, formInputsForDailyActions: 0, backfillIndependent: true, cumulativeUnknownDates: true, runLabels: true, sameKeyRecovery: true, calendarLocal: true, widths}
}
