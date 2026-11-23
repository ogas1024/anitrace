// A fresh ui_history_fixture on 18004: every mutation below is a real page action.
async page => {
  const origin = 'http://127.0.0.1:18004', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  const get = async path => {
    const response = await page.request.get(origin + '/api/v1' + path)
    assert(response.ok(), path + ' failed'); return response.json()
  }
  const watching = () => get(`/works/${work}/watching`)
  const viewings = () => get(`/works/${work}/viewings`)
  const dialog = () => page.getByRole('dialog')
  const choose = async (control, value) => {
    await control.click(); await page.locator(`[role=option][data-value="${value}"]`).click()
  }
  await page.setViewportSize({width: 1440, height: 1000})
  await page.goto(origin + `/subjects/${work}`)
  await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
  await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
  await page.getByRole('button', {name: '登录', exact: true}).click()
  await page.locator('.episode-tile').first().waitFor()
  const integrations = await get('/integrations')
  assert(integrations.find(item => item.provider === 'emby').state === 'not_configured', 'Emby must be completely unconfigured')
  assert((await get(`/works/${work}`)).bindings.length === 0, 'Core fixture must have no media binding')
  const state = page.getByRole('combobox', {name: '《葬送的芙莉莲》观看状态', exact: true})
  async function change(value) {
    await choose(state, value)
    if (['watching', 'completed'].includes(value)) {
      await dialog().getByRole('button', {name: value === 'watching' ? '确认在看' : '确认看完', exact: true}).click()
      await dialog().waitFor({state: 'hidden'})
    }
    await page.waitForFunction(value => document.querySelector('.collection-picker [role=combobox]')?.dataset.value === value, value)
  }
  await change('watching')
  const firstRun = (await watching()).current_run.id
  const tile = number => page.locator('.episode-tile').filter({has: page.locator('.episode-tile-number', {hasText: new RegExp(`^${number}$`)})})
  await tile('03').click()
  await dialog().getByRole('button', {name: '看完这集', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  await tile('06').click()
  await dialog().getByRole('button', {name: '已经看到这里', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  const chapters = (await get(`/works/${work}/episodes`)).items
  assert(chapters.filter(ep => ep.episode_type === 0 && ep.sort <= 6).every(ep => ep.run_completed && ep.episode_status === 'completed'), 'Page progress must reach Bangumi and local history')
  await change('on_hold')
  assert((await watching()).current_run.state === 'paused', 'Pause retains the current round')
  await change('watching')
  assert((await watching()).current_run.id === firstRun, 'Resume must reuse the round')
  await change('completed')
  assert(!(await watching()).current_run && (await viewings()).total === 1, 'Completion ends exactly one viewing')
  await change('watching')
  const secondRun = (await watching()).current_run.id
  assert(secondRun !== firstRun && (await viewings()).total === 2, 'Rewatch opens a second viewing')
  await page.getByRole('tab', {name: '观看历程', exact: true}).click()
  await page.getByRole('button', {name: '补录', exact: true}).click()
  assert((await dialog().locator('.watch-time-field > summary').innerText()).includes('时间未知'), 'Backfill must start with unknown time')
  await dialog().getByRole('button', {name: '记下这次观看', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  await page.locator('.watch-completion').waitFor()
  const unknown = (await get(`/timeline?work_id=${work}&time=unknown`)).items.find(item => item.kind === 'work_completed')
  assert(unknown && unknown.watch_time.precision === 'unknown', 'Unknown backfill must persist independently')
  await page.locator('.watch-completion summary').click()
  await page.locator('.watch-completion').getByRole('button', {name: '修正', exact: true}).click()
  await dialog().locator('.watch-time-field > summary').click()
  await choose(dialog().getByRole('combobox', {name: '时间精度', exact: true}), 'year')
  await dialog().getByRole('textbox', {name: '观看日期', exact: true}).fill('2018')
  await dialog().getByRole('button', {name: '保存修正', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  assert((await watching()).current_run.id === secondRun && (await viewings()).total === 3, 'Correction preserves the active round and count')
  const before = await (await page.request.get(origin + '/__fixture')).json()
  await page.getByRole('link', {name: '观看记录', exact: true}).first().click()
  await page.waitForURL(origin + '/history')
  await page.waitForFunction(() => document.querySelectorAll('.history-page .timeline-event').length === 3
    && !document.querySelector('.page-transition[inert]')
    && getComputedStyle(document.querySelector('.history-page').closest('.page-transition')).opacity === '1')
  await page.locator('.collection-toast.visible').waitFor({state: 'hidden'})
  const global = await get('/timeline?from_date=2018-01-01&to_date=2018-12-31')
  assert(global.items.some(item => item.id === unknown.id && item.watch_time.value === '2018'), 'Both timelines must show the same correction')
  const after = await (await page.request.get(origin + '/__fixture')).json()
  assert(before.upstream_requests === after.upstream_requests, 'Global history must be local')
  await page.screenshot({path: 'docs/ui-h06-core-desktop.png'})
  const widths = []
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({width, height: 1000})
    const size = await page.evaluate(() => ({width: innerWidth, scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth}))
    assert(size.scroll <= size.client, 'Core timeline must fit'); widths.push(size)
    if (width === 390) await page.screenshot({path: 'docs/ui-h06-core-mobile.png'})
  }
  await page.emulateMedia({reducedMotion: 'reduce'})
  if (await page.getByRole('button', {name: '切换浅色外观', exact: true}).count()) await page.getByRole('button', {name: '切换浅色外观', exact: true}).click()
  await page.screenshot({path: 'docs/ui-h06-core-light.png'})
  await page.goto(origin + '/settings?section=data')
  await page.getByRole('button', {name: '导出 JSON', exact: true}).waitFor()
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', {name: '导出 JSON', exact: true}).click()
  await (await downloadPromise).saveAs('docs/h06-browser-export.json')
  const exported = await get('/export')
  assert(exported.history.runs.length === 2 && exported.history.records.some(row => row.id === unknown.id && row.watch_time.value === '2018'), 'Downloaded export must contain page-created facts')
  await page.goto(origin + '/settings?section=account')
  await page.getByRole('button', {name: '退出登录', exact: true}).click()
  await page.getByRole('button', {name: '登录', exact: true}).waitFor()
  assert((await page.request.get(origin + '/api/v1/timeline')).status() === 401, 'Logout revokes private history access')
  return {passed: true, emby: 'not_configured', bindings: 0, page_flow: 'start → episode → cumulative progress → pause/resume → complete → rewatch → unknown backfill → year correction → both timelines → download → logout', runs: 2, viewings: 3, local_timeline_upstream_delta: 0, widths}
}
