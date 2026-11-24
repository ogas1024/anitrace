// Run against the signed-in synthetic detail page in the resource-summary suite.
async page => {
  const sections = page.locator('.detail-grid > section')
  const tmdb = page.getByRole('region', {name: 'TMDB', exact: true})
  const edit = tmdb.getByRole('button', {name: '编辑 TMDB 链接'})
  for (const width of [1280, 820, 360]) {
    await page.setViewportSize({width, height: 800})
    const headings = await sections.locator(':scope > h2, :scope > .section-heading > h2').allTextContents()
    if (headings.join('/') !== 'TMDB/当前资源/媒体库') throw Error('Expected three sibling sections: ' + headings.join('/'))
    if (await page.getByRole('navigation', {name: '作品相关链接'}).getByRole('button').count()) {
      throw Error('Edit control in external links')
    }
    const boxes = await sections.evaluateAll(elements => elements.map(el => el.getBoundingClientRect().toJSON()))
    const [strip, resource, media] = boxes
    if (strip.bottom > resource.top || strip.bottom > media.top) throw Error('TMDB must precede both panels')
    if (await tmdb.getByRole('link').count() <= 1 && strip.height > 64) throw Error('Single TMDB entry took more than one row')
    if (width > 760 ? resource.top !== media.top || resource.width <= media.width
      : media.top < resource.bottom) throw Error('Unexpected resource and media layout')
    await edit.click()
    await page.getByRole('dialog', {name: '编辑 TMDB 链接'}).waitFor()
    await page.keyboard.press('Escape')
    if (!await edit.evaluate(el => el === document.activeElement)) throw Error('Focus did not return to TMDB')
  }
  return {sections: 3, widths: [1280, 820, 360]}
}
