// Real detail page with synthetic saved resources.
async page => {
  const work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const source = 'https://example.org/releases/23'
  const title = '[发布组] 动画／特别篇 ' + '1080p-HEVC-简繁内封-'.repeat(16)
  let savedTitle = title, inspections = 0
  page.on('request', req => {if (req.url().endsWith('/resources/inspect')) inspections++})
  await page.route('**/api/v1/works/' + work, async route => {
    const res = await route.fetch()
    if (!res.ok()) return route.fulfill({response: res})
    const data = await res.json()
    await route.fulfill({json: {...data, resource: {...data.resource, source_title: savedTitle, source_url: source}}})
  })
  await page.goto('http://127.0.0.1:18004/subjects/' + work)
  await page.locator('.source-link, .login-panel').first().waitFor()
  if (await page.locator('.login-panel').isVisible()) {
    await page.getByRole('textbox', {name: '账号'}).fill('admin')
    await page.getByRole('textbox', {name: '密码'}).fill('history-ui-fixture')
    await page.getByRole('button', {name: '登录', exact: true}).click()
  }
  const section = page.locator('#resource')
  for (const width of [1280, 360]) {
    await page.setViewportSize({width, height: 800})
    const link = section.getByRole('link', {name: title, exact: true})
    await link.waitFor()
    if (await link.getAttribute('href') !== source || !await section.getByText('example.org', {exact: true}).isVisible()) throw Error('Wrong saved resource')
    if (await section.evaluate(el => el.scrollWidth > el.clientWidth + 1)) throw Error('Overflow at ' + width)
    const trigger = section.locator('.saved-title > summary')
    await trigger.focus()
    if ((await trigger.boundingBox()).height < 44) throw Error('Small disclosure target')
    await page.emulateMedia({reducedMotion: width === 360 ? 'reduce' : 'no-preference'})
    await page.keyboard.press('Enter')
    const motion = await trigger.locator('.ui-disclosure-chevron').evaluate(async el => {
      const transitions = el.getAnimations()
      await Promise.all(transitions.map(item => item.finished))
      return {moved: transitions.length > 0, rotated: getComputedStyle(el).transform}
    })
    if (motion.moved !== (width !== 360) || !motion.rotated.startsWith('matrix(-1,')) throw Error('Incorrect disclosure motion ' + JSON.stringify(motion))
    if (!await section.locator('.saved-title p').isVisible()) throw Error('Full title missing')
    await page.keyboard.press('Space')
    if (await section.locator('.saved-title p').isVisible()) throw Error('Space did not close the disclosure')
    await section.screenshot({path: 'docs/resource-summary-' + width + '.png'})
  }
  savedTitle = null
  await page.reload()
  await section.getByRole('link', {name: 'example.org', exact: true}).waitFor()
  if (inspections) throw Error('Summary triggered resource inspection')
  return {widths: [1280, 360], inspections}
}
