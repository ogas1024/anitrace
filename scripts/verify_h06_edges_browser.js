// Fresh synthetic app: current timeline pagination and a concurrent edit conflict.
async page => {
  const origin = 'http://127.0.0.1:18004', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  await page.goto(origin + '/history')
  await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
  await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
  await page.getByRole('button', {name: '登录', exact: true}).click()
  await page.locator('.history-page').waitFor()
  await page.request.get(origin + `/api/v1/works/${work}/episodes`)
  await page.evaluate(async work => {
    const {csrf_token} = await (await fetch('/api/v1/auth/session')).json()
    for (let index = 0; index < 27; index++) {
      const response = await fetch(`/api/v1/works/${work}/watch-records`, {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf_token, 'Idempotency-Key': crypto.randomUUID()},
        body: JSON.stringify({kind: 'episode_completed', episode_id: 101, run_id: null,
          watch_time: {precision: 'day', value: '2010-07-01', timezone: 'Asia/Singapore'}, sync_episode: false}),
      })
      if (response.status !== 201) throw new Error('Synthetic edge seed failed')
    }
  }, work)
  const before = await (await page.request.get(origin + '/__fixture')).json()
  await page.goto(origin + '/history?from=2010-01-01&to=2010-12-31')
  await page.locator('.history-page .timeline-event').waitFor()
  const details = page.locator('.history-page .timeline-event-detail')
  await details.locator(':scope > summary').click()
  assert(await details.locator('.history-record-list > li').count() === 24, 'First page must be bounded')
  await page.getByRole('button', {name: '更早的记录', exact: true}).click()
  await page.waitForFunction(() => document.querySelectorAll('.history-page .history-record-list > li').length === 27)
  assert(await page.locator('.history-page .timeline-event').count() === 1, 'Same-day context must merge across pages')
  assert(await page.getByRole('button', {name: '更早的记录', exact: true}).count() === 0, 'All rows loaded')
  const data = await (await page.request.get(origin + '/api/v1/timeline?from_date=2010-01-01&to_date=2010-12-31')).json()
  const row = data.items[0]
  await details.getByRole('button', {name: '修正', exact: true}).first().click()
  const dialog = page.locator('dialog[open]')
  await dialog.locator('.watch-time-field > summary').click()
  await dialog.getByRole('textbox', {name: '观看日期', exact: true}).fill('2011-07-01')
  await page.evaluate(async row => {
    const {csrf_token} = await (await fetch('/api/v1/auth/session')).json()
    const response = await fetch(`/api/v1/watch-records/${row.id}`, {method: 'PATCH',
      headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf_token, 'Idempotency-Key': crypto.randomUUID()},
      body: JSON.stringify({expected_revision: row.revision, watch_time: {precision: 'day', value: '2010-07-02', timezone: 'Asia/Singapore'}})})
    if (response.status !== 200) throw new Error('Synthetic concurrent edit failed')
  }, row)
  await dialog.getByRole('button', {name: '保存修正', exact: true}).click()
  await dialog.getByRole('alert').first().waitFor()
  assert(await dialog.getByRole('textbox', {name: '观看日期', exact: true}).inputValue() === '2011-07-01', 'Conflict must retain the user draft')
  await page.keyboard.press('Escape')
  await page.getByRole('button', {name: '继续编辑草稿', exact: true}).click()
  assert(await dialog.getByRole('textbox', {name: '观看日期', exact: true}).inputValue() === '2011-07-01', 'Reopening must retain the conflicting draft')
  await dialog.getByRole('button', {name: '还原草稿', exact: true}).click()
  const after = await (await page.request.get(origin + '/__fixture')).json()
  assert(after.upstream_requests === before.upstream_requests, 'Paging and corrections must not query providers')
  return {passed: true, pagination: [24, 27], merged_events: 1, conflict_draft_retained: true, reopened_draft_retained: true, upstream_delta: 0}
}
