// Fully enabled synthetic Emby: real source route, database and page actions.
async page => {
  const origin = 'http://127.0.0.1:18007', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  const get = async path => (await page.request.get(origin + '/api/v1' + path)).json()
  const observations = async () => (await page.request.post(origin + '/__emby/observations')).json()
  const play = async mode => (await page.request.post(origin + '/__emby/play', {data: {mode}})).json()
  const choose = async (control, value) => {
    await control.click(); await page.locator(`[role=option][data-value="${value}"]`).click()
  }
  const dialog = () => page.locator('dialog[open]')
  await page.setViewportSize({width: 1440, height: 1000})
  await page.goto(origin + '/settings?section=media')
  await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
  await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
  await page.getByRole('button', {name: '登录', exact: true}).click()
  const settings = page.locator('.emby-watching-settings')
  await settings.getByText('自动记录播放', {exact: true}).click()
  for (const name of ['接收我的播放记录', '可靠完成自动记入历史', '自动同步新完成的 Bangumi 集状态']) {
    await page.waitForFunction(name => document.querySelector(`[aria-label="${name}"]`)?.getAttribute('aria-checked') === 'true', name)
  }
  const initialRun = (await get(`/works/${work}/watching`)).current_run.id
  const complete = await play('complete')
  assert(complete.status === 202, 'Source HTTP route must accept the complete sample sequence')
  const recorded = (await get('/emby/evidence?state=recorded')).items
  const completion = recorded.find(row => row.id === complete.evidence_id)
  assert(completion && completion.reason === 'coverage_v1' && completion.record_ids.length === 1, 'Reliable playback automatically creates one record')
  assert((await get('/emby/evidence?state=pending')).total === 0, 'Reliable completion requires no manual confirmation')
  assert((await get(`/works/${work}/watching`)).current_run.id === initialRun, 'Episode completion must not end the viewing')
  const beforeReplay = await observations()
  assert(beforeReplay.bangumi_status === 3 && beforeReplay.bangumi_writes === 1 && beforeReplay.emby_writes === 0, 'Only the explicit chapter is written; Emby stays read-only: ' + JSON.stringify(beforeReplay))
  assert((await play('duplicate')).duplicate, 'Repeated stop must reuse evidence')
  assert(JSON.stringify(await observations()) === JSON.stringify(beforeReplay), 'Duplicate must not query or write providers')
  await page.goto(origin + `/subjects/${work}`)
  await page.getByRole('tab', {name: '观看历程', exact: true}).click()
  const history = page.locator('.single-viewing-history')
  await history.locator('.timeline-event-detail > summary').click()
  await history.locator('.record-source > summary').click()
  await history.getByText('Emby 观看记录', {exact: false}).waitFor()
  await history.screenshot({path: 'docs/ui-emby-auto-record-desktop.png'})
  await page.setViewportSize({width: 390, height: 1000})
  await history.screenshot({path: 'docs/ui-emby-auto-record-mobile.png'})
  await page.setViewportSize({width: 1440, height: 1000})
  await history.getByRole('button', {name: '修正', exact: true}).click()
  await dialog().locator('.watch-time-field > summary').click()
  await choose(dialog().getByRole('combobox', {name: '时间精度', exact: true}), 'year')
  await dialog().getByRole('textbox', {name: '观看日期', exact: true}).fill('2018')
  await dialog().getByRole('button', {name: '保存修正', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  await play('duplicate')
  const fixed = (await get(`/timeline?work_id=${work}&from_date=2018-01-01&to_date=2018-12-31`)).items[0]
  assert(fixed.id === completion.record_ids[0] && fixed.source.kind === 'emby' && fixed.watch_time.value === '2018', 'Manual correction keeps Emby provenance and survives replay')
  await history.locator('.timeline-event-detail > summary').click()
  await history.getByRole('button', {name: '撤销误记', exact: true}).click()
  await history.getByRole('button', {name: '确认撤销', exact: true}).click()
  await page.waitForFunction(async work => (await (await fetch(`/api/v1/timeline?work_id=${work}&from_date=2018-01-01&to_date=2018-12-31`)).json()).total === 0, work)
  await play('duplicate')
  assert((await get(`/timeline?work_id=${work}&from_date=2018-01-01&to_date=2018-12-31`)).total === 0, 'Replay must not resurrect a retraction')
  const state = page.getByRole('combobox', {name: '《葬送的芙莉莲》观看状态', exact: true})
  async function change(value) {
    await choose(state, value)
    if (['watching', 'completed'].includes(value)) {
      await dialog().getByRole('button', {name: value === 'watching' ? '确认在看' : '确认看完', exact: true}).click()
      await dialog().waitFor({state: 'hidden'})
    }
    await page.waitForFunction(value => document.querySelector('.collection-picker [role=combobox]')?.dataset.value === value, value)
  }
  await change('on_hold'); await change('watching')
  assert((await get(`/works/${work}/watching`)).current_run.id === initialRun, 'Emby-enabled pause/resume reuses the run')
  await change('completed'); await change('watching')
  assert((await get(`/works/${work}/viewings`)).total === 2, 'Manual completion and rewatch remain available')
  await page.request.post(origin + '/__emby/failure')
  const weak = await play('weak')
  assert(weak.status === 202 && (await get('/emby/evidence?state=pending')).items.some(row => row.reason === 'source_unavailable'), 'Lost Emby produces pending evidence')
  await page.getByRole('button', {name: '补录', exact: true}).click()
  await dialog().getByRole('button', {name: '记下这次观看', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  assert((await get(`/works/${work}/viewings`)).total === 3, 'Unavailable Emby must not block manual history')
  await page.goto(origin + '/settings?section=media')
  await settings.getByText('自动记录播放', {exact: true}).click()
  await settings.getByRole('switch', {name: '接收我的播放记录', exact: true}).click()
  await page.waitForFunction(() => document.querySelector('[aria-label="接收我的播放记录"]')?.getAttribute('aria-checked') === 'false')
  assert((await play('weak')).duplicate, 'Existing evidence can still be recognized while disabled')
  await page.getByRole('link', {name: '观看资料', exact: true}).click()
  const download = page.waitForEvent('download')
  await page.getByRole('button', {name: '导出 JSON', exact: true}).click()
  await (await download).saveAs('docs/emby-enabled-export.json')
  const document = await get('/export')
  assert(document.history.emby_mappings.length === 1 && document.history.emby_evidence.length > 0
    && document.history.records.some(row => row.id === fixed.id && row.retracted && row.watch_time.value === '2018'), 'Export retains mapping, evidence, correction and suppression')
  await page.goto(origin + '/history?time=unknown')
  await page.locator('.history-page .timeline-event').first().waitFor()
  await page.waitForFunction(() => !document.querySelector('.page-transition[inert]') && !document.querySelector('.collection-toast.visible'))
  const widths = []
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({width, height: 1000})
    const size = await page.evaluate(() => ({width: innerWidth, scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth}))
    assert(size.scroll <= size.client, 'Emby-enabled timeline must fit'); widths.push(size)
    if (width === 390) await page.screenshot({path: 'docs/ui-emby-enabled-mobile.png'})
  }
  return {passed: true, reliable_auto_record: true, no_confirmation: true, chapter_sync: true, remote_emby_writes: 0,
    duplicate_provider_delta: 0, correction_and_retraction_preserved: true, emby_failure_manual_flow: true,
    export_evidence_preserved: true, viewings: 3, widths}
}
