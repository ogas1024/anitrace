// Authenticated search page, fresh synthetic DB, one write per explicit action.
async page => {
  const origin = 'http://127.0.0.1:18008'
  const assert = (value, message) => { if (!value) throw new Error(message) }
  const requests = []
  page.on('request', request => requests.push(new URL(request.url()).pathname))
  await page.setViewportSize({width: 390, height: 844})
  await page.goto(origin + '/search?q=fixture')
  await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
  await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
  await page.getByRole('button', {name: '登录', exact: true}).click()
  const card = page.locator('.poster-card').filter({hasText: '合成动画 999'})
  const quick = card.getByRole('button', {name: /加入想看/})
  const picker = card.getByRole('combobox')
  const state = value => page.waitForFunction(value => document.querySelector('.poster-card [role=combobox]')?.dataset.value === value, value)
  const mode = data => page.request.post(origin + '/__p5', {data})
  await quick.waitFor()

  // Hold the actual successful response until the pre-confirmation UI is inspected.
  let release
  const gate = new Promise(resolve => { release = resolve })
  await page.route('**/works/*/collection', async route => {
    const response = await route.fetch()
    await gate
    await route.fulfill({response})
  }, {times: 1})
  await quick.tap()
  await card.getByText('保存中…').waitFor()
  assert(await quick.isDisabled() && await picker.isDisabled(), 'Duplicate submission is blocked')
  assert(await picker.getAttribute('data-value') !== 'wish', 'Wish must wait for a receipt')
  assert(!await card.getByRole('alert').count(), 'In-flight write is not an error')
  const start = performance.now()
  release()
  await state('wish')
  const updateMs = Math.round(performance.now() - start)
  assert(requests.filter(path => path.endsWith('/search')).length === 2, 'Only initial document and API search')
  await mode({lose_response: true})
  await picker.tap()
  await page.locator('[role=option][data-value=on_hold]').tap()
  const check = card.getByRole('button', {name: '核对这部作品'})
  await check.waitFor()
  assert(await picker.getAttribute('data-value') === 'wish', 'Unknown outcome retains confirmed wish')
  await page.reload()
  await check.waitFor()
  await check.evaluate(button => button.scrollIntoView({block: 'center'}))
  await page.screenshot({path: 'docs/collection-pending-mobile.png'})
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Pending UI fits mobile')
  await mode({lose_response: false})
  await check.tap()
  await state('on_hold')
  await check.waitFor({state: 'hidden'})
  assert(requests.filter(path => path.endsWith('/confirm-collection')).length === 1, 'Manual single-work readback')
  assert(!requests.some(path => path.endsWith('/sync/bangumi')), 'No full collection scan')
  await mode({reject: true})
  await picker.tap()
  await page.locator('[role=option][data-value=dropped]').tap()
  await card.getByRole('alert').waitFor()
  assert(await picker.getAttribute('data-value') === 'on_hold', 'Definite refusal retains confirmed state')
  await mode({reject: false})
  // Lose the client response after a real fixture commit. Wait through the
  // browser deadline and let the normal request-key lookup recover the receipt.
  const lookup = page.waitForRequest(request => request.url().includes('/operations/by-request-key/'))
  await page.route('**/works/*/collection', async route => {
    const response = await route.fetch()
    await lookup
    await route.fulfill({response}).catch(() => {}) // Browser has already timed out.
  }, {times: 1})
  await picker.tap()
  await page.locator('[role=option][data-value=dropped]').tap()
  await lookup
  await state('dropped')
  const {writes} = await (await page.request.get(origin + '/__p5')).json()
  assert(writes.length === 4, 'Reload, timeout and recovery do not replay writes')
  return {update_after_releasing_response_ms: updateMs, explicit_writes: writes.length}
}
