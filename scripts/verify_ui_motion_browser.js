// A synthetic ui_history_fixture on 18004. Checks running motion, not just CSS declarations.
async page => {
  const origin = 'http://127.0.0.1:18004', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  const moving = async selector => page.waitForFunction(selector => document.querySelector(selector)?.getAnimations().some(a => a.playState === 'running'), selector, {timeout: 3000})
  await page.unrouteAll({behavior: 'wait'})
  assert((await page.request.get(origin + '/__fixture')).ok(), 'Synthetic fixture required')
  await page.emulateMedia({reducedMotion: 'no-preference'})
  await page.setViewportSize({width: 390, height: 844})
  await page.goto(`${origin}/subjects/${work}`)
  await page.locator('.episode-tile, .login-panel').first().waitFor()
  if (await page.getByRole('button', {name: '登录', exact: true}).count()) {
    await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
    await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
    await page.getByRole('button', {name: '登录', exact: true}).click()
  }
  await page.getByRole('button', {name: '编辑资源', exact: true}).waitFor()
  await page.getByRole('link', {name: '想看', exact: true}).last().click()
  await page.waitForFunction(() => document.querySelector('.page-transition[inert]'), {timeout: 3000})
  await page.waitForFunction(() => {
    const p = document.querySelector('.page-transition:not([inert])')
    const opacity = p && Number(getComputedStyle(p).opacity)
    return p && opacity > 0 && opacity < 1
  }, undefined, {timeout: 3000})
  const routeDuring = await page.locator('.page-transition:not([inert])').evaluate(el => getComputedStyle(el).opacity)
  await page.waitForFunction(() => getComputedStyle(document.querySelector('.page-transition')).opacity === '1')
  await page.locator('.library-page').waitFor()
  const libraryWidths = []
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({width, height: 844})
    const size = await page.evaluate(() => ({width: innerWidth, scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth}))
    assert(size.scroll <= size.client, 'Library filters fit ' + width); libraryWidths.push(size)
  }
  await page.setViewportSize({width: 390, height: 844})
  await page.getByRole('button', {name: '已入库', exact: true}).click()
  await page.waitForURL('**/library/wish?media=present')
  await page.waitForFunction(() => document.querySelector('.media-filters [aria-pressed=true]')?.textContent === '已入库')
  assert(await page.getByRole('button', {name: '已入库', exact: true}).getAttribute('aria-pressed') === 'true', 'ToggleGroup selection follows the URL')
  await page.getByRole('button', {name: '全部', exact: true}).click()
  await page.waitForURL('**/library/wish')
  const indicator = page.locator('.mobile-nav-indicator')
  const before = await indicator.boundingBox()
  await page.getByRole('link', {name: '看过', exact: true}).last().click()
  await page.waitForFunction(() => {
    const el = document.querySelector('.mobile-nav-indicator')
    return el && getComputedStyle(el).transform !== 'none'
  }, undefined, {timeout: 3000})
  const navDuring = await indicator.evaluate(el => getComputedStyle(el).transform)
  await page.waitForFunction(() => !document.querySelector('.page-transition[inert]') && getComputedStyle(document.querySelector('.page-transition')).opacity === '1')
  const after = await indicator.boundingBox()
  assert(after.x > before.x + 30, 'Navigation selection moves to the destination')
  const paths = await page.locator('.mobile-nav a svg path').evaluateAll(els => els.map(el => el.getAttribute('d')))
  assert(paths[0].startsWith('M2 12s3.5-7') && paths[1] === 'M6 4h12v17l-6-4-6 4Z' && paths[2] === 'm5 12 4 4L19 6' && paths[3].startsWith('M3 12a9'), 'Original four navigation glyphs are preserved')
  await page.goto(`${origin}/subjects/${work}`)
  await page.getByRole('button', {name: '编辑资源', exact: true}).click()
  await moving('dialog[open]')
  const panelDuring = await page.locator('dialog[open]').evaluate(el => ({opacity: getComputedStyle(el).opacity, transform: getComputedStyle(el).transform}))
  await page.keyboard.press('Escape')
  await page.locator('dialog[open]').waitFor({state: 'hidden'})
  const state = page.getByRole('combobox', {name: '《葬送的芙莉莲》观看状态', exact: true})
  await state.click(); await moving('.ui-select-popup[data-open]')
  const popupDuring = await page.locator('.ui-select-popup[data-open]').evaluate(el => el.getAnimations().map(a => ({playState: a.playState, duration: a.effect.getTiming().duration})))
  await page.keyboard.press('Escape'); await page.getByRole('listbox').waitFor({state: 'hidden'})
  const edit = page.getByRole('button', {name: '编辑资源', exact: true})
  await edit.hover(); await page.mouse.down()
  await page.waitForFunction(() => {
    const el = [...document.querySelectorAll('[data-slot=button]')].find(el => el.textContent.trim() === '编辑资源')
    return el && parseFloat(getComputedStyle(el).scale) < .99
  }, undefined, {timeout: 3000})
  const pressed = await edit.evaluate(el => getComputedStyle(el).scale)
  await page.mouse.move(1, 1); await page.mouse.up()
  assert(Number(pressed) < 1, 'A press has a real visual response')
  const widths = []
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({width, height: 1000})
    const size = await page.evaluate(() => ({width: innerWidth, scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth}))
    assert(size.scroll <= size.client, 'Work fits ' + width); widths.push(size)
  }
  await page.setViewportSize({width: 1440, height: 1000})
  await page.evaluate(() => new Promise(resolve => {window.scrollTo({top: 0, behavior: 'instant'}); requestAnimationFrame(() => requestAnimationFrame(resolve))}))
  await page.screenshot({path: 'docs/ui-motion-work-dark.png', animations: 'disabled'})
  await page.setViewportSize({width: 390, height: 844})
  await page.getByRole('button', {name: '切换浅色外观', exact: true}).click()
  await page.screenshot({path: 'docs/ui-motion-work-light-mobile.png', animations: 'disabled'})
  await page.getByRole('button', {name: '编辑资源', exact: true}).click()
  await page.screenshot({path: 'docs/ui-motion-form-light-mobile.png', animations: 'disabled'})
  await page.keyboard.press('Escape')
  // Reduced motion removes page/panel/press movement while retaining all controls.
  await page.emulateMedia({reducedMotion: 'reduce'})
  await edit.click()
  await page.locator('dialog[open]').waitFor()
  const reducedPanel = await page.locator('dialog[open]').evaluate(el => ({transform: getComputedStyle(el).transform, animations: el.getAnimations().filter(a => a.playState === 'running').length}))
  assert(reducedPanel.transform === 'none' && reducedPanel.animations === 0, 'Reduced-motion panel is still usable without animation')
  await page.keyboard.press('Escape')
  await page.getByRole('link', {name: '设置', exact: true}).click()
  await page.locator('.settings-page').waitFor()
  await page.getByRole('button', {name: '设置目录'}).click()
  await page.getByRole('link', {name: '作品展示', exact: true}).click()
  const preference = page.getByRole('switch', {name: '显示评分与排名', exact: true})
  await preference.waitFor()
  assert(await preference.evaluate(el => getComputedStyle(el).transitionDuration) === '0s', 'Reduced-motion switch is static')
  await page.screenshot({path: 'docs/ui-motion-settings-light-mobile.png', animations: 'disabled'})
  await page.getByRole('button', {name: '切换深色外观', exact: true}).click()
  await page.emulateMedia({reducedMotion: 'no-preference'})
  await page.setViewportSize({width: 1440, height: 1000})
  await page.screenshot({path: 'docs/ui-motion-settings-dark.png', animations: 'disabled'})
  await page.unrouteAll({behavior: 'wait'})
  return {passed: true, routeDuring, navDuring, panelDuring, popupDuring, pressed, originalNavigationGlyphs: true, reducedPanel, widths, libraryWidths}
}
