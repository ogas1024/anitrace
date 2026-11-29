// Fresh isolated ui_history_fixture.py --port 18004 --frontend-directory <staged build>.
async page => {
  const choose = async (control, value) => {
    await control.click()
    await page.locator(`[role="option"][data-value="${value}"]`).click()
  }
  const origin = 'http://127.0.0.1:18004', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  const get = async path => (await page.request.get(origin + path)).json()
  const mode = async mode => page.request.post(origin + '/__fixture', {data: {mode}})
  const summary = () => get(`/api/v1/works/${work}/watching`)
  const viewings = () => get(`/api/v1/works/${work}/viewings`)
  const episodes = async () => (await get(`/api/v1/works/${work}/episodes`)).items
  const dialog = () => page.getByRole('dialog')
  const state = page.getByRole('combobox', {name: '《葬送的芙莉莲》观看状态', exact: true})
  const tile = n => page.locator('.episode-tile').filter({has: page.locator('.episode-tile-number', {hasText: new RegExp(`^${n}$`)})})
  await page.setViewportSize({width: 1440, height: 1000})
  await page.unrouteAll({behavior: 'wait'})
  await page.goto(`${origin}/subjects/${work}`)
  await page.reload()
  await page.locator('.episode-tile, .login-panel').first().waitFor()
  if (await page.getByRole('button', {name: '登录', exact: true}).count()) {
    await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
    await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
    await page.getByRole('button', {name: '登录', exact: true}).click()
  }
  await tile('03').waitFor()
  assert((await viewings()).total === 0, 'Fresh fixture required')
  await state.click()
  await page.getByRole('listbox').waitFor()
  assert(await page.getByRole('option').count() === 5, 'One menu must contain the five states')
  await page.keyboard.press('Escape')
  await state.focus()
  await choose(state, 'watching')
  await dialog().getByRole('button', {name: '取消', exact: true}).waitFor()
  await page.keyboard.press('Escape')
  assert((await viewings()).total === 0 && await state.getAttribute('data-value') === 'completed', 'Cancelling state confirmation creates no history')
  assert(await state.evaluate(el => document.activeElement === el), 'Escape restores state-control focus')
  async function change(target) {
    await choose(state, target)
    if (['watching', 'completed'].includes(target)) {
      assert(await dialog().locator('input:visible,select:visible').count() === 0, 'State confirmation has no form')
      await dialog().getByRole('button', {name: target === 'completed' ? '确认看完' : '确认在看', exact: true}).click()
      await dialog().waitFor({state: 'hidden'})
    }
    await page.waitForFunction(target => document.querySelector('.collection-picker [role=combobox]')?.dataset.value === target, target)
  }
  let finishWrite
  const receipt = new Promise(resolve => {finishWrite = resolve})
  await page.route('**/works/*/collection', async route => {
    const response = await route.fetch()
    await receipt
    await route.fulfill({response})
  }, {times: 1})
  await choose(state, 'watching')
  await dialog().getByRole('button', {name: '确认在看', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  await page.getByText('正在向 Bangumi 确认…', {exact: true}).waitFor()
  assert(await state.isDisabled() && await state.getAttribute('data-value') === 'completed', 'Pending state stays visible and cannot be sent twice')
  finishWrite()
  await page.waitForFunction(() => document.querySelector('.collection-picker [role=combobox]')?.dataset.value === 'watching')
  const run = (await summary()).current_run.id
  assert((await viewings()).total === 1, 'First state transition creates one local viewing')
  assert(await page.locator('.watching-more').count() === 0, 'No duplicated watching menu')
  for (const target of ['on_hold', 'dropped', 'wish', 'watching']) {
    await change(target)
    assert((await summary()).current_run.id === run && (await viewings()).total === 1, 'Unfinished state changes stay in the same round')
  }
  await tile('03').click()
  await dialog().getByRole('button', {name: '看完这集', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  await tile('03').click()
  assert(await dialog().getByRole('button', {name: '已看过', exact: true}).isDisabled(), 'No episode-level rewatch action')
  await dialog().getByRole('button', {name: '撤销已看', exact: true}).click()
  const localAttempts = []
  await page.route('**/episode-undo', route => {
    localAttempts.push({key: route.request().headers()['idempotency-key'], body: route.request().postData()})
    return localAttempts.length === 1 ? route.fulfill({status: 503, contentType: 'application/json', body: JSON.stringify({error: {message: '合成本地响应丢失'}})}) : route.continue()
  })
  const beforeLocalRecovery = (await get('/__fixture')).upstream_writes
  await dialog().getByRole('button', {name: '确认撤销', exact: true}).click()
  await dialog().getByRole('button', {name: '确认本地保存（同一请求）', exact: true}).click()
  await dialog().getByRole('button', {name: '同步取消已看', exact: true}).waitFor()
  assert(localAttempts.length === 2 && JSON.stringify(localAttempts[0]) === JSON.stringify(localAttempts[1]), 'Local undo recovery freezes the original request identity')
  assert((await get('/__fixture')).upstream_writes === beforeLocalRecovery, 'Local recovery never sends the remote phase automatically')
  await page.unroute('**/episode-undo')
  await dialog().getByRole('button', {name: '同步取消已看', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  let rows = await episodes(), third = rows.find(ep => ep.sort === 3 && ep.episode_type === 0)
  assert(!third.run_completed && third.episode_status === 'uncollected' && !third.completed_records.length, 'Local and remote undo must both persist')
  assert((await viewings()).total === 1 && (await summary()).current_run.id === run, 'Undo never changes item rounds')
  await tile('8.5').click()
  await dialog().getByRole('button', {name: '已经看到这里', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  // Rejection retains the local undo, and reports the remote failure separately.
  await mode('reject')
  await tile('06').click()
  await dialog().getByRole('button', {name: '撤销已看', exact: true}).click()
  await dialog().getByRole('button', {name: '确认撤销', exact: true}).click()
  await dialog().getByText('本地集记录已撤销。', {exact: true}).waitFor()
  await dialog().getByRole('alert').first().waitFor()
  assert(await dialog().getByRole('button', {name: '确认撤销', exact: true}).count() === 0, 'A finished local undo must not be repeated')
  await dialog().getByRole('button', {name: '完成', exact: true}).click()
  await mode('ready')
  rows = await episodes()
  assert(!rows.find(ep => ep.sort === 6 && ep.episode_type === 0).run_completed, 'Rejected remote undo preserves local correction')
  // A lost remote reply is recovered by observing, never by writing again.
  await mode('lost')
  await tile('07').click()
  await dialog().getByRole('button', {name: '撤销已看', exact: true}).click()
  await dialog().getByRole('button', {name: '确认撤销', exact: true}).click()
  await dialog().getByRole('button', {name: '只读确认结果', exact: true}).waitFor()
  const writes = (await get('/__fixture')).upstream_writes
  await mode('ready'); await mode('confirm')
  await dialog().getByRole('button', {name: '只读确认结果', exact: true}).click()
  await dialog().getByRole('button', {name: '完成', exact: true}).click()
  assert((await get('/__fixture')).upstream_writes === writes, 'Undo recovery must be read-only')
  assert((await viewings()).total === 1, 'Episode corrections remain decorative item history')
  await tile('8.5').click()
  await dialog().getByRole('button', {name: '撤销已看', exact: true}).click()
  await page.setViewportSize({width: 390, height: 900})
  await page.screenshot({path: 'docs/ui-state-episode-undo-mobile.png'})
  await dialog().getByRole('button', {name: '确认撤销', exact: true}).click()
  await dialog().waitFor({state: 'hidden'})
  assert((await summary()).resume_point.position_seconds === 0, 'Undoing the anchor resumes at its beginning')
  await change('completed')
  assert((await viewings()).total === 1 && !(await summary()).current_run, 'Completion ends this round exactly once')
  await change('watching')
  assert((await viewings()).total === 2 && (await summary()).current_run.id !== run, 'Only a new item-level viewing adds a round')
  await page.getByRole('tab', {name: '观看历程', exact: true}).click()
  await page.locator('.watch-run-heading h3').first().waitFor()
  const headings = await page.locator('.watch-run-heading h3').allTextContents()
  assert(headings.join('|') === '二刷正在看|一刷已看完', 'Simple item-level labels')
  const widths = []
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({width, height: 1000})
    const size = await page.evaluate(() => ({width: innerWidth, scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth}))
    assert(size.scroll <= size.client, 'History must fit viewport'); widths.push(size)
  }
  await page.setViewportSize({width: 390, height: 1000})
  await page.locator('#watching .timeline-event').first().waitFor()
  await page.getByText('正在读取观看记录…', {exact: true}).first().waitFor({state: 'hidden'})
  await page.locator('#watching').evaluate(el => el.scrollIntoView({block: 'start', behavior: 'instant'}))
  await page.screenshot({path: 'docs/ui-state-watching-mobile.png'})
  return {passed: true, oneFiveStateMenu: true, episodeUndoLocalAndRemote: true, failurePreservesCorrection: true, readonlyRecovery: true, itemRoundsOnly: true, headings, widths}
}
