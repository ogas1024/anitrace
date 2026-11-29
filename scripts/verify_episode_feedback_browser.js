// Fresh ui_history_fixture; synthetic authenticated data, no real provider writes.
async page => {
  const origin = 'http://127.0.0.1:18004', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  const panel = () => page.locator('.quick-watch-popover[data-open]')
  const tile = number => page.locator('.episode-tile').filter({has: page.locator('.episode-tile-number', {hasText: new RegExp(`^${number}$`)})})
  const get = async path => (await page.request.get(origin + path)).json()
  const mode = async mode => page.request.post(origin + '/__fixture', {data: {mode}})
  const closed = () => page.locator('.quick-watch-popover').waitFor({state: 'hidden'})
  const choose = async (control, value) => {await control.click(); await page.locator(`[role="option"][data-value="${value}"]`).click()}
  await page.setViewportSize({width: 1440, height: 1000})
  await page.goto(`${origin}/subjects/${work}`)
  await page.locator('.episode-tile, .login-panel').first().waitFor()
  if (await page.getByRole('button', {name: '登录', exact: true}).count()) {
    await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
    await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
    await page.getByRole('button', {name: '登录', exact: true}).click()
  }
  const initialWrites = (await get('/__fixture')).upstream_writes
  await tile('02').click()
  await page.mouse.click(10, 500)
  await closed()
  assert(await tile('02').evaluate(el => el === document.activeElement), 'Outside dismissal restores the episode focus')
  await tile('02').click()
  const firstLabel = await panel().getAttribute('aria-labelledby')
  const compactBounds = await panel().boundingBox()
  assert(compactBounds.width <= 296 && compactBounds.height <= 230, 'Daily actions stay a compact menu')
  assert(await panel().locator('input:visible').count() === 0, 'Advanced options stay out of the daily path')
  await tile('02').click()
  await page.waitForFunction(first => {
    const panel = document.querySelector('.quick-watch-popover[data-open]')
    return panel && panel.getAttribute('aria-labelledby') !== first
  }, firstLabel)
  await page.keyboard.press('Escape'); await closed()
  await tile('02').focus(); await page.keyboard.press('Enter')
  await page.waitForFunction(() => document.querySelector('.quick-watch-popover[data-open]')?.contains(document.activeElement))
  await panel().locator('.quick-options > summary').click()
  await panel().locator('.watch-time-field > summary').click()
  const precision = panel().getByRole('combobox', {name: '时间精度', exact: true})
  await precision.click(); await page.getByRole('listbox').waitFor()
  await page.keyboard.press('Escape'); await page.getByRole('listbox').waitFor({state: 'hidden'})
  assert(await panel().count() === 1 && await precision.evaluate(el => el === document.activeElement), 'Nested Escape closes only the time menu')
  await choose(precision, 'year')
  await panel().getByRole('textbox', {name: '观看日期', exact: true}).fill('2019')
  let release, attempts = 0
  const gate = new Promise(resolve => {release = resolve})
  await page.route('**/watch-records', async route => {
    attempts++
    await gate
    return route.fulfill({status: 400, contentType: 'application/json', body: JSON.stringify({error: {code: 'SYNTHETIC_VALIDATION', message: '合成校验失败，请核对日期'}})})
  })
  await panel().getByRole('button', {name: '看完这集', exact: true}).click()
  await panel().getByRole('button', {name: '正在记录…', exact: true}).waitFor()
  assert(await panel().getByRole('button', {name: '正在记录…', exact: true}).isDisabled(), 'The submitting action is disabled')
  assert(await panel().getByRole('button', {name: '已经看到这里', exact: true}).isDisabled(), 'Other writes are disabled while submitting')
  assert(await panel().getByRole('button', {name: '关闭观看操作', exact: true}).isDisabled(), 'Close is disabled during submission')
  assert(await panel().getByRole('textbox', {name: '观看日期', exact: true}).isDisabled(), 'Draft fields freeze during submission')
  assert(await panel().locator('.history-spinner').first().evaluate(el => el.getAnimations().some(a => a.playState === 'running')), 'The loading indicator actually animates')
  await page.keyboard.press('Escape'); await page.mouse.click(10, 500)
  assert(await panel().count() === 1 && attempts === 1, 'Busy dismissal cannot hide or repeat a write')
  release()
  await panel().getByRole('alert').waitFor()
  assert(await panel().getByRole('textbox', {name: '观看日期', exact: true}).inputValue() === '2019', 'A rejected save preserves the input')
  await page.unroute('**/watch-records')
  // A slow unrelated settings refresh must not keep the episode controls busy.
  let releaseSettings
  const settingsGate = new Promise(resolve => {releaseSettings = resolve})
  await page.route('**/api/v1/integrations', async route => {
    const response = await route.fetch()
    await settingsGate
    await route.fulfill({response}).catch(() => {})
  }, {times: 1})
  await panel().getByRole('button', {name: '看完这集', exact: true}).click()
  await closed()
  releaseSettings()
  assert((await page.locator('.collection-toast').textContent()).includes('已记下这集'), 'Success remains visible after the panel closes')
  assert(await tile('02').getAttribute('aria-label').then(text => text.includes('看过')), 'Success refreshes the episode state')
  assert(await tile('02').evaluate(el => el === document.activeElement), 'Success returns focus to the same episode')

  await mode('reject'); await tile('03').click()
  await panel().getByRole('button', {name: '看完这集', exact: true}).click()
  await panel().getByText(/本地观看记录已保存。Bangumi 未同步/).waitFor()
  assert(await panel().getByRole('button', {name: '看完这集', exact: true}).count() === 0, 'A saved local record cannot be created again after remote failure')
  await page.keyboard.press('Escape'); await closed()
  assert((await page.locator('#watching > .history-feedback').innerText()).includes('Bangumi 未同步'), 'The partial result stays available after dismissal')
  await mode('ready'); await tile('04').click()
  assert(await panel().getByRole('button', {name: '看完这集', exact: true}).isEnabled(), 'An earlier failure does not close or contaminate the next episode draft')
  await mode('lost')
  await panel().getByRole('button', {name: '看完这集', exact: true}).click()
  await panel().getByRole('button', {name: '只读确认结果', exact: true}).waitFor()
  const writesBeforeConfirm = (await get('/__fixture')).upstream_writes
  assert((await panel().innerText()).includes('待确认'), 'Uncertain results are distinguishable from success and rejection')
  await mode('ready'); await mode('confirm')
  await panel().getByRole('button', {name: '只读确认结果', exact: true}).click()
  await closed()
  assert((await get('/__fixture')).upstream_writes === writesBeforeConfirm, 'Late success is recovered without resending the remote write')

  const knownBefore = (await get(`/api/v1/timeline?work_id=${work}`)).items
  const unknownBefore = (await get(`/api/v1/timeline?work_id=${work}&time=unknown`)).total
  await tile('05').click()
  await panel().getByRole('button', {name: '已经看到这里', exact: true}).click(); await closed()
  assert((await page.locator('.collection-toast').textContent()).includes('已按所选时间补齐观看记录'), 'Cumulative success reports the batch recording')
  assert((await get(`/api/v1/timeline?work_id=${work}&time=unknown`)).total === unknownBefore, 'A dated batch does not add undated history')
  const batchKnown = (await get(`/api/v1/timeline?work_id=${work}`)).items
  const added = batchKnown.filter(row => !knownBefore.some(prior => prior.id === row.id))
  assert(added.map(row => row.episode.sort).sort().join('|') === '1|5' && added[0].watch_time.value === added[1].watch_time.value, 'The missing first episode and target share the batch time')
  assert(knownBefore.every(row => JSON.stringify(batchKnown.find(next => next.id === row.id)?.watch_time) === JSON.stringify(row.watch_time)), 'Earlier known times are preserved')

  // The server saved this local-only record, but its reply was lost. Explicit
  // recovery must reuse its exact key/body and close only after confirmation.
  await tile('06').click(); await panel().locator('.quick-options > summary').click()
  await panel().getByRole('checkbox').uncheck()
  const localRequests = []
  await page.route('**/watch-records', async route => {
    localRequests.push({body: route.request().postData(), key: route.request().headers()['idempotency-key']})
    if (localRequests.length > 1) return route.continue()
    await route.fetch()
    return route.fulfill({status: 503, contentType: 'application/json', body: JSON.stringify({error: {message: '合成本地响应丢失'}})})
  })
  const beforeLocal = (await get('/__fixture')).upstream_writes
  await panel().getByRole('button', {name: '看完这集', exact: true}).click()
  await panel().getByRole('button', {name: '确认本地保存（同一请求）', exact: true}).click(); await closed()
  assert(localRequests.length === 2 && JSON.stringify(localRequests[0]) === JSON.stringify(localRequests[1]), 'Local recovery uses the original immutable request')
  assert((await get('/__fixture')).upstream_writes === beforeLocal, 'Local-only recording and recovery do not write Bangumi')
  await page.unroute('**/watch-records')

  await mode('long_title'); await page.reload()
  const sizes = [], motion = [], screenshot = 'docs/ui-episode-feedback'
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({width, height: 844})
    await tile('07').click()
    await page.waitForFunction(() => document.querySelector('.quick-watch-popover')?.getAnimations().some(a => a.playState === 'running'))
    motion.push(await panel().evaluate(el => getComputedStyle(el).transform))
    await page.waitForFunction(() => !document.querySelector('.quick-watch-popover')?.getAnimations().some(a => a.playState === 'running'))
    const bounds = await panel().boundingBox()
    assert(bounds.x >= 0 && bounds.x + bounds.width <= width && bounds.y >= 0 && bounds.y + bounds.height <= 844, 'Long-title panel fits ' + width)
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), 'No page overflow at ' + width)
    sizes.push({width, bounds})
    await page.screenshot({path: `${screenshot}-${width}.png`})
    await page.keyboard.press('Escape'); await closed()
  }
  await page.emulateMedia({reducedMotion: 'reduce'})
  await page.getByRole('button', {name: '切换浅色外观', exact: true}).click()
  await tile('07').click()
  const reduced = await panel().evaluate(el => ({transform: getComputedStyle(el).transform, moving: el.getAnimations().filter(a => a.playState === 'running').length}))
  assert(reduced.transform === 'none' && reduced.moving === 0, 'Reduced motion removes popup movement')
  await page.screenshot({path: 'docs/ui-episode-feedback-light-reduced.png'})
  let finishReduced
  const reducedGate = new Promise(resolve => {finishReduced = resolve})
  await page.route('**/watch-records', async route => {
    await reducedGate
    return route.fulfill({status: 400, contentType: 'application/json', body: JSON.stringify({error: {message: '合成减少动态效果验收'}})})
  })
  await panel().getByRole('button', {name: '看完这集', exact: true}).click()
  await panel().getByRole('button', {name: '正在记录…', exact: true}).waitFor()
  assert(await panel().locator('.history-spinner').first().evaluate(el => !el.getAnimations().some(a => a.playState === 'running')), 'Reduced motion keeps loading text without spinning')
  finishReduced()
  await panel().getByRole('alert').waitFor()
  await page.unroute('**/watch-records')
  await page.keyboard.press('Escape'); await closed()
  await page.setViewportSize({width: 390, height: 844})
  await tile('07').tap()
  assert(await panel().getByRole('button', {name: '看完这集', exact: true}).isVisible(), 'Touch opens the episode actions')
  await page.touchscreen.tap(2, 500); await closed()
  await page.emulateMedia({reducedMotion: 'no-preference'})
  return {passed: true, initialWrites, loadingLocksAndDraftRetention: true, successClosesAndRestoresFocus: true, partialFailureVisible: true, readonlyRecovery: true, localRecoverySameIdentity: true, cumulativeSuccess: true, sizes, motion, reduced}
}
