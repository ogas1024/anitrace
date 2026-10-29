// Fresh synthetic fixture. Sample live hover transitions, not only final styles.
async page => {
  const origin = 'http://127.0.0.1:18004', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  await page.setViewportSize({width: 1440, height: 1000})
  await page.goto(`${origin}/subjects/${work}`)
  await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
  await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
  await page.getByRole('button', {name: '登录', exact: true}).click()
  await page.locator('.episode-tile').first().waitFor()
  await page.waitForFunction(() => !document.querySelector('.page-transition[inert]') && getComputedStyle(document.querySelector('.page-transition')).opacity === '1')
  const samples = []
  async function hover(control, name, light = false) {
    await control.scrollIntoViewIfNeeded()
    await page.mouse.move(1, 1)
    await control.evaluate(el => new Promise(resolve => {
      function settled() {if (el.getAnimations().some(a => a.playState === 'running')) requestAnimationFrame(settled); else resolve()}
      requestAnimationFrame(settled)
    }))
    const before = await control.evaluate(el => {const b = el.getBoundingClientRect(); return {x: b.x, y: b.y, width: b.width, height: b.height, shadow: getComputedStyle(el).boxShadow}})
    await control.hover()
    const frames = await control.evaluate(el => new Promise(resolve => {
      const frames = []
      function sample() {
        const b = el.getBoundingClientRect()
        frames.push({x: b.x, y: b.y, width: b.width, height: b.height, shadow: getComputedStyle(el).boxShadow})
        if (frames.length < 24) requestAnimationFrame(sample); else resolve(frames)
      }
      requestAnimationFrame(sample)
    }))
    assert(frames.every(frame => ['x', 'y', 'width', 'height'].every(key => Math.abs(frame[key] - before[key]) < .25)), name + ' stays still throughout hover')
    if (light) assert(frames.some(frame => frame.shadow !== before.shadow), name + ' has a visible light response')
    samples.push({name, before, after: frames.at(-1), frames: frames.length})
  }
  await hover(page.getByRole('button', {name: '编辑资源', exact: true}), 'shared button')
  await hover(page.locator('.episode-tile').nth(2), 'episode tile', true)
  await page.locator('.episode-tile').nth(2).click()
  await hover(page.getByRole('button', {name: '看完这集', exact: true}), 'episode menu action', true)
  await page.keyboard.press('Escape')
  await page.locator('.quick-watch-popover').waitFor({state: 'hidden'})
  await page.getByRole('link', {name: '看过', exact: true}).first().click()
  await page.locator('.poster-card').first().waitFor()
  await page.waitForFunction(() => !document.querySelector('.page-transition[inert]') && getComputedStyle(document.querySelector('.page-transition')).opacity === '1')
  await hover(page.locator('.poster-frame').first(), 'poster frame', true)
  await hover(page.locator('.poster-frame img').first(), 'poster artwork')
  await page.getByRole('button', {name: '切换浅色外观', exact: true}).click()
  await hover(page.locator('.poster-frame').first(), 'light poster frame', true)
  return {passed: true, stableHoverGeometry: true, ambientLightFeedback: true, samples}
}
