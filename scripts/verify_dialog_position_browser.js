// Fresh ui_history_fixture; synthetic data, no real provider calls.
async page => {
  const origin = 'http://127.0.0.1:18004', work = '6a159d80-58cd-4eab-9fbc-8c918c6c12d8'
  const screenshot = 'docs/ui-dialog-resource'
  const assert = (value, message) => {if (!value) throw new Error(message)}
  const dialog = () => page.locator('dialog[open]')
  const placements = []
  async function placement(name, width, height) {
    await dialog().waitFor()
    await page.waitForFunction(() => !document.querySelector('dialog[open]')?.getAnimations().some(a => a.playState === 'running'))
    const box = await dialog().boundingBox()
    // The root reserves a stable scrollbar gutter even while the modal locks
    // scrolling. Native dialog auto margins center in that available width.
    const viewportWidth = await page.evaluate(() => document.documentElement.getBoundingClientRect().width)
    assert(box.x >= 0 && box.y >= 0 && box.x + box.width <= width + 1 && box.y + box.height <= height + 1, `${name} stays within the viewport`)
    assert(Math.abs(box.x + box.width / 2 - viewportWidth / 2) <= 1, `${name} is horizontally centered: ${JSON.stringify(box)}`)
    if (width > 640) assert(Math.abs(box.y + box.height / 2 - height / 2) <= 1, `${name} is vertically centered: ${JSON.stringify(box)}`)
    else assert(Math.abs(box.y + box.height - height) <= 1, `${name} sits at the bottom on mobile`)
    assert(await dialog().evaluate(el => el.scrollWidth <= el.clientWidth + 1), `${name} has no horizontal overflow`)
    placements.push({name, width, height, box})
  }
  async function dismiss(trigger) {
    await page.keyboard.press('Escape')
    await dialog().waitFor({state: 'hidden'})
    assert(await trigger.evaluate(el => el === document.activeElement), 'Closing restores the trigger focus')
  }
  await page.setViewportSize({width: 1440, height: 1000})
  await page.goto(`${origin}/subjects/${work}`)
  await page.locator('.episode-tile, .login-panel').first().waitFor()
  if (await page.getByRole('button', {name: '登录', exact: true}).count()) {
    await page.getByRole('textbox', {name: '账号', exact: true}).fill('admin')
    await page.getByRole('textbox', {name: '密码', exact: true}).fill('history-ui-fixture')
    await page.getByRole('button', {name: '登录', exact: true}).click()
  }
  const edit = page.getByRole('button', {name: '编辑资源', exact: true})
  for (const [width, height] of [[1440, 1000], [1440, 600], [390, 844], [320, 568]]) {
    await page.setViewportSize({width, height})
    await edit.click()
    await placement('resource', width, height)
    await page.screenshot({path: `${screenshot}-initial-${width}-${height}.png`})
    await dialog().getByRole('textbox', {name: '备注', exact: false}).fill('长备注与未保存草稿。'.repeat(100))
    await dialog().locator('.tag-adjustments > summary').click()
    await placement('expanded-resource', width, height)
    const save = dialog().getByRole('button', {name: '保存修改', exact: true})
    await save.scrollIntoViewIfNeeded()
    const saveBox = await save.boundingBox()
    assert(saveBox.y >= 0 && saveBox.y + saveBox.height <= height, 'The save action is reachable by scrolling')
    await page.screenshot({path: `${screenshot}-${width}-${height}.png`})
    await dismiss(edit)
    await edit.click()
    assert(await dialog().getByRole('textbox', {name: '备注', exact: false}).inputValue() === '长备注与未保存草稿。'.repeat(100), 'Reopening preserves the unsaved resource draft')
    await dialog().locator('.tag-adjustments > summary').click()
    // Dismiss with a real backdrop click as well as Escape.
    await page.mouse.click(width / 2, 2)
    await dialog().waitFor({state: 'hidden'})
    assert(await edit.evaluate(el => el === document.activeElement), 'Backdrop dismissal restores focus')
  }
  await page.setViewportSize({width: 1440, height: 1000})
  const media = page.getByRole('button', {name: '关联媒体', exact: true})
  await media.click()
  await placement('media', 1440, 1000)
  await dismiss(media)
  await page.getByRole('tab', {name: '观看历程', exact: true}).click()
  const history = page.getByRole('button', {name: '补录', exact: true})
  await history.click()
  await placement('history', 1440, 1000)
  await dismiss(history)
  const state = page.locator('.collection-picker [role=combobox]')
  const targetState = await state.getAttribute('data-value') === 'completed' ? 'watching' : 'completed'
  await state.click()
  await page.locator(`[role=option][data-value=${targetState}]`).click()
  await placement('state-confirmation', 1440, 1000)
  await page.keyboard.press('Escape')
  await dialog().waitFor({state: 'hidden'})
  // Episode actions already use an anchored popover; keep their geometry intact.
  await page.getByRole('tab', {name: '集数', exact: true}).click()
  const tile = page.locator('.episode-tile').filter({has: page.locator('.episode-tile-number', {hasText: /^07$/})})
  await tile.click()
  await page.waitForFunction(() => !document.querySelector('.quick-watch-popover')?.getAnimations().some(a => a.playState === 'running'))
  const popupBox = await page.locator('.quick-watch-popover[data-open]').boundingBox()
  const tileBox = await tile.boundingBox()
  assert(popupBox.x >= 0 && popupBox.x + popupBox.width <= 1440 && popupBox.y >= 0 && popupBox.y + popupBox.height <= 1000, 'Episode actions stay inside the viewport')
  assert(Math.abs(popupBox.y - tileBox.y) <= popupBox.height + tileBox.height + 16, 'Episode actions stay near their trigger')
  await page.keyboard.press('Escape')
  // Theme and reduced motion must preserve placement too.
  await page.getByRole('button', {name: '切换浅色外观', exact: true}).click()
  await page.emulateMedia({reducedMotion: 'reduce'})
  await edit.click()
  await placement('light-reduced-resource', 1440, 1000)
  assert(await dialog().evaluate(el => getComputedStyle(el).transform === 'none'), 'Reduced motion removes the panel transform')
  await page.screenshot({path: 'docs/ui-dialog-resource-light-reduced.png'})
  await dismiss(edit)
  return {passed: true, placements, draftsAndFocus: true, episodePopover: popupBox}
}
