// Authenticated library with a local fixture. Check the user's path through filters and detail.
async page => {
  const base = 'http://127.0.0.1:18004'
  await page.goto(base + '/library/completed?offset=24')
  await page.locator('.login-panel, .library-toolbar').first().waitFor()
  if (await page.locator('.login-panel').isVisible()) {
    await page.getByRole('textbox', {name: '账号'}).fill('admin')
    await page.getByRole('textbox', {name: '密码'}).fill('history-ui-fixture')
    await page.getByRole('button', {name: '登录', exact: true}).click()
  }
  const sort = page.getByRole('combobox', {name: '收藏排序'})
  for (const [width, value] of [[1280, 'score_desc'], [360, 'updated_asc']]) {
    await page.setViewportSize({width, height: 800})
    await sort.click()
    await page.locator('.ui-select-popup[data-open]:not([data-starting-style])').waitFor()
    await page.waitForFunction(() => document.getAnimations().every(a => a.playState !== 'running'))
    await page.screenshot({path: 'docs/library-sort-' + width + '.png'})
    await page.locator('[role=option][data-value=' + value + ']').click()
    await page.waitForURL(url => url.searchParams.get('sort') === value && !url.searchParams.has('offset'))
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw Error('Overflow at ' + width)
  }
  const link = page.locator('.poster-grid a').first()
  await link.click()
  await page.locator('.back-link').click()
  await page.waitForURL('**/library/completed?sort=updated_asc')
  await page.getByRole('button', {name: '已入库', exact: true}).click()
  await page.waitForURL(url => url.searchParams.get('media') === 'present' && url.searchParams.get('sort') === 'updated_asc')
  await page.reload()
  if (await sort.getAttribute('data-value') !== 'updated_asc') throw Error('Lost sort on reload')
  return {sort: 'updated_asc', media: 'present'}
}
