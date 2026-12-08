// Mobile viewport simulation with a real document layout, synthetic search provider and no native keyboard.
async page => {
  const assert = (ok, message) => { if (!ok) throw new Error(message) }
  await page.setViewportSize({width: 360, height: 800})
  await page.goto('http://127.0.0.1:18008/library/watching')
  await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
  await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
  await page.getByRole('button', {name: '登录', exact: true}).click()
  const toggle = page.getByRole('button', {name: '搜索作品', exact: true})
  const input = page.locator('#mobile-query')
  const submit = page.locator('.search-fab-go')
  const emptyQuery = '没有匹配的测试词'
  await page.route(url => url.pathname === '/api/v1/search' && url.searchParams.get('q') === emptyQuery,
    route => route.fulfill({json: {items: [], total: 0, limit: 24, offset: 0}}))

  const viewport = (height, offsetTop, type) => page.evaluate(({height, offsetTop, type}) => {
    Object.defineProperties(visualViewport, {
      height: {value: height ?? document.documentElement.clientHeight, configurable: true},
      offsetTop: {value: offsetTop, configurable: true},
    })
    visualViewport.dispatchEvent(new Event(type))
  }, {height, offsetTop, type})

  const controlsAboveKeyboard = () => page.evaluate(() => {
    const top = visualViewport.offsetTop
    const bottom = top + visualViewport.height
    return ['#mobile-query', '.search-fab-go'].every(selector => {
      const control = document.querySelector(selector).getBoundingClientRect()
      return control.width > 0 && control.top >= top && control.bottom <= bottom - 12
    })
  })

  await toggle.tap()
  assert(await input.evaluate(el => el === document.activeElement), 'Tapping the search button focuses the input')
  await viewport(410, 0, 'resize')
  assert(await controlsAboveKeyboard(), 'The query and submit controls stay above the keyboard')
  const dock = page.locator('.search-fab')
  const firstTop = (await dock.boundingBox()).y
  await viewport(410, 74, 'scroll')
  assert((await dock.boundingBox()).y - firstTop === 74, 'The expanded dock follows a panned visual viewport')
  assert(await controlsAboveKeyboard(), 'Controls stay within the panned visual viewport')
  await page.waitForFunction(() => document.querySelector('.search-fab').getBoundingClientRect().width >= 327)
  await page.screenshot({path: 'docs/ui-search-keyboard-mobile.png', clip: {x: 0, y: 74, width: 360, height: 410}})

  await input.fill(emptyQuery)
  assert(new URL(page.url()).pathname === '/library/watching', 'Typing does not navigate before submit')
  await input.press('Enter')
  await page.waitForURL(url => url.searchParams.get('q') === emptyQuery)
  assert(!await input.evaluate(el => el === document.activeElement), 'Keyboard submit releases the input focus')
  await viewport(null, 0, 'resize')
  assert(await dock.evaluate(el => Math.abs(innerHeight - el.getBoundingClientRect().bottom - 94) < 1), 'The dock returns above the bottom navigation')
  await page.getByRole('heading', {name: '没有找到这部作品'}).waitFor()
  await input.tap()
  await viewport(300, 0, 'resize')
  assert(await controlsAboveKeyboard(), 'The input stays reachable when editing an empty-result query')
  await input.fill('fixture')
  await submit.tap()
  await page.waitForURL(url => url.searchParams.get('q') === 'fixture')
  await viewport(null, 0, 'resize')
  await page.getByRole('button', {name: '《合成动画 999》加入想看', exact: true}).waitFor()
  await page.goBack()
  await page.waitForFunction(q => document.querySelector('#mobile-query').value === q, emptyQuery)

  await page.setViewportSize({width: 1280, height: 860})
  await page.keyboard.press('/')
  assert(await page.locator('#header-query').evaluate(el => el === document.activeElement), 'Desktop slash shortcut still focuses the header search')
  assert(!await dock.isVisible(), 'The mobile dock is hidden on desktop')
  return {passed: true, keyboard: 'simulated VisualViewport resize and scroll', widths: [360, 1280]}
}
