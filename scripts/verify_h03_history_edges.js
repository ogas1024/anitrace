// Run after verify_h03_browser.js against the same new synthetic ui_history_fixture.py.
async (page) => {
  const origin = 'http://127.0.0.1:18003', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  const get = async path => (await page.request.get(origin + path)).json()
  assert((await page.request.get(origin + '/__fixture')).status() === 200, 'Synthetic fixture required')
  await page.setViewportSize({width: 1440, height: 1000})
  await page.goto(`${origin}/subjects/${work}#watching`)
  await page.getByRole('button', {name: '作品历史', exact: true}).click()
  await page.waitForFunction(() => document.querySelector('.work-history select')?.options.length === 4)
  const data = await get(`/api/v1/works/${work}/watching`)
  await page.getByRole('combobox', {name: '观看轮次', exact: true}).selectOption(data.runs[0].id)
  await page.getByRole('button', {name: '修正本轮起止与结果', exact: true}).click()
  const dialog = () => page.locator('dialog[open]')
  const save = async () => {
    await dialog().getByRole('button', {name: '确认保存', exact: true}).click()
    await dialog().getByRole('button', {name: '完成', exact: true}).waitFor()
    const feedback = await dialog().locator('.history-feedback').innerText()
    await dialog().getByRole('button', {name: '完成', exact: true}).click()
    return feedback
  }
  await dialog().getByRole('combobox', {name: '本轮结果', exact: true}).selectOption('completed')
  await dialog().getByRole('combobox', {name: '时间精度', exact: true}).nth(1).selectOption('day')
  await save()
  assert((await get(`/api/v1/works/${work}/watching`)).runs[0].result === 'completed', 'Run result must persist')
  await page.getByRole('button', {name: '已经看到', exact: true}).click()
  await dialog().getByRole('combobox', {name: '章节', exact: true}).selectOption('102')
  await dialog().getByRole('checkbox', {name: '另行更新 Bangumi 章节状态'}).check()
  await dialog().getByRole('combobox', {name: '章节目标状态', exact: true}).selectOption('dropped')
  await dialog().getByRole('checkbox', {name: 'SP 1 · 番外：旅途的间隙', exact: true}).check()
  const batch = await save()
  const episodes = await get(`/api/v1/works/${work}/episodes`)
  assert(episodes.items.find(e => e.episode_id === 103).episode_status === 'dropped', 'Selected SP must change')
  assert(episodes.items.find(e => e.episode_id === 102).episode_status === 'uncollected', 'Unselected decimal chapter must stay unchanged')
  // Saving a different record must not mark a hidden, unsubmitted draft as saved.
  await page.getByRole('button', {name: '补录观看', exact: true}).click()
  await dialog().getByRole('combobox', {name: '时间精度', exact: true}).selectOption('year')
  await dialog().getByRole('textbox', {name: '观看日期', exact: true}).fill('2012')
  await page.keyboard.press('Escape')
  await page.getByRole('combobox', {name: '观看轮次', exact: true}).selectOption('')
  await page.locator('.history-group > summary').first().click()
  await page.getByRole('button', {name: '修正', exact: true}).first().click()
  await save()
  await page.getByRole('button', {name: '补录观看', exact: true}).click()
  assert(await dialog().getByRole('textbox', {name: '观看日期', exact: true}).inputValue() === '2012', 'Hidden draft must remain')
  assert(await dialog().getByRole('button', {name: '确认保存', exact: true}).count() === 1, 'Unsubmitted draft must remain editable')
  await page.keyboard.press('Escape')
  const before = await get('/__fixture')
  // Seed local facts through authenticated REST, then exercise actual timeline pagination.
  await page.evaluate(async work => {
    const session = await (await fetch('/api/v1/auth/session')).json()
    for (let i = 0; i < 27; i++) {
      const response = await fetch(`/api/v1/works/${work}/watch-records`, {
        method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token, 'Idempotency-Key': crypto.randomUUID()},
        body: JSON.stringify({kind: 'work_completed', watch_time: {precision: 'day', value: '2010-07-01', timezone: 'Asia/Singapore'}, sync_episode: false}),
      })
      if (response.status !== 201) throw new Error('Synthetic seed failed')
    }
  }, work)
  await page.goto(`${origin}/history?from=2010-01-01&to=2010-12-31`)
  await page.locator('.history-count').filter({hasText: '24 / 27'}).waitFor()
  assert(await page.locator('.history-group').count() === 1, 'One day/work/independent group required')
  await page.locator('.history-group > summary').click()
  await page.getByRole('button', {name: '加载更多记录', exact: true}).click()
  await page.locator('.history-count').filter({hasText: '27 / 27'}).waitFor()
  assert(await page.locator('.history-group').count() === 1 && await page.locator('.history-record-list > li').count() === 27, 'Cross-page group must merge without loss')
  const item = (await get('/api/v1/timeline?from_date=2010-01-01&to_date=2010-12-31')).items[0]
  await page.getByRole('button', {name: '修正', exact: true}).first().click()
  await dialog().getByRole('textbox', {name: '观看日期', exact: true}).fill('2011-07-01')
  await page.evaluate(async item => {
    const session = await (await fetch('/api/v1/auth/session')).json()
    const response = await fetch(`/api/v1/watch-records/${item.id}`, {
      method: 'PATCH', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token, 'Idempotency-Key': crypto.randomUUID()},
      body: JSON.stringify({expected_revision: item.revision, watch_time: {precision: 'day', value: '2010-07-02', timezone: 'Asia/Singapore'}}),
    })
    if (response.status !== 200) throw new Error('Synthetic concurrent correction failed')
  }, item)
  await dialog().getByRole('button', {name: '确认保存', exact: true}).click()
  await dialog().getByRole('alert').first().waitFor()
  assert(await dialog().getByRole('textbox', {name: '观看日期', exact: true}).inputValue() === '2011-07-01', 'Revision conflict must retain draft')
  await dialog().getByRole('button', {name: '还原草稿', exact: true}).click()
  const after = await get('/__fixture')
  assert(after.upstream_requests === before.upstream_requests, 'Local history must not read upstream')
  return {passed: true, runCorrection: true, selectedSPOnly: true, unrelatedDraftRetained: true, mergedRows: 27, revisionConflictRetained: true, upstreamDelta: after.upstream_requests - before.upstream_requests, batch}
}
