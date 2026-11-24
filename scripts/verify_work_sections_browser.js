// Run against the signed-in synthetic detail page in the resource-summary suite.
async page => {
  const sections = page.locator('.detail-grid > section')
  const tmdb = page.getByRole('region', {name: 'TMDB', exact: true})
  const edit = tmdb.getByRole('button', {name: '编辑 TMDB 链接'})
  for (const width of [1280, 820, 360]) {
    await page.setViewportSize({width, height: 800})
    const headings = await sections.locator(':scope > .section-heading > h2').allTextContents()
    if (headings.join('/') !== '当前资源/媒体库/TMDB') throw Error('Expected three sibling sections: ' + headings.join('/'))
    if (await page.getByRole('navigation', {name: '作品相关链接'}).getByRole('button').count()) {
      throw Error('Edit control in external links')
    }
    const boxes = await sections.evaluateAll(elements => elements.map(el => el.getBoundingClientRect().toJSON()))
    if (width > 960 ? boxes.some(box => box.top !== boxes[0].top)
      : boxes.slice(1).some((box, i) => box.top < boxes[i].bottom)) throw Error('Unexpected section layout')
    await edit.click()
    await page.getByRole('dialog', {name: '编辑 TMDB 链接'}).waitFor()
    await page.keyboard.press('Escape')
    if (!await edit.evaluate(el => el === document.activeElement)) throw Error('Focus did not return to TMDB')
  }
  return {sections: 3, widths: [1280, 820, 360]}
}
