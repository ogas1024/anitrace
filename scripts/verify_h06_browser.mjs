// pnpm build first. Uses an installed Playwright module, a private browser context,
// fresh synthetic databases and loopback-only HTTP. Existing listeners are never stopped.
import {createRequire} from 'node:module'
import {spawn} from 'node:child_process'
import {mkdtemp, readFile, writeFile, mkdir, copyFile} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import path from 'node:path'
import net from 'node:net'
import {fileURLToPath} from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const require = createRequire(import.meta.url)
const {chromium} = require(process.env.ANITRACE_PLAYWRIGHT_MODULE || 'playwright')
const output = process.argv[2] || await mkdtemp(path.join(tmpdir(), 'anitrace-h06-browser-'))
await mkdir(output, {recursive: true})
// Keep a person's long-running synthetic preview intact during regressions.
const uiPort = Number(process.env.ANITRACE_H06_UI_PORT || 18004)
if (!Number.isInteger(uiPort) || uiPort < 1024 || uiPort > 65535) throw new Error('Invalid synthetic UI port')
const suites = [
  ['settings', 'ui_history_fixture', 18004, ['verify_settings_browser.js']],
  ['resource-summary', 'ui_history_fixture', 18004, ['verify_resource_summary_browser.js', 'verify_work_sections_browser.js']],
  ['collection-sort', 'ui_history_fixture', 18004, ['verify_collection_sort_browser.js']],
  ['dialogs', 'ui_history_fixture', 18004, ['verify_dialog_position_browser.js']],
  ['cumulative-time', 'ui_history_fixture', 18004, ['verify_cumulative_time_browser.js']],
  ['hover', 'ui_history_fixture', 18004, ['verify_hover_feedback_browser.js']],
  ['episodes', 'ui_history_fixture', 18004, ['verify_episode_feedback_browser.js']],
  ['experience', 'ui_history_fixture', 18004, ['verify_history_experience_browser.js', 'verify_local_viewings_browser.js']],
  ['state', 'ui_history_fixture', 18004, ['verify_state_watching_browser.js']],
  ['controls', 'ui_history_fixture', 18004, ['verify_ui_controls_browser.js']],
  ['motion', 'ui_history_fixture', 18004, ['verify_ui_motion_browser.js']],
  ['baseline', 'ui_h04_fixture', 18005, ['verify_h04_browser.js']],
  ['auxiliary', 'ui_h05_fixture', 18006, ['verify_h05_browser.js']],
  ['emby-enabled', 'ui_emby_acceptance_fixture', 18007, ['verify_emby_enabled_browser.js']],
  ['media-link', 'ui_media_link_fixture', 18009, ['verify_media_link_browser.js']],
  ['edges', 'ui_history_fixture', 18004, ['verify_h06_edges_browser.js']],
  ['core', 'ui_history_fixture', 18004, ['verify_h06_core_browser.js']],
  ['p5', 'ui_p5_fixture', 18008, ['verify_p5_browser.js']],
  ['mobile-search', 'ui_p5_fixture', 18008, ['verify_mobile_search_browser.js']],
  ['collection-latency', 'ui_p5_fixture', 18008, ['verify_collection_latency_browser.js']],
].filter(([name]) => !process.env.ANITRACE_H06_SUITES || process.env.ANITRACE_H06_SUITES.split(',').includes(name))
const report = {environment: 'synthetic authenticated application; fake external HTTP', suites: []}
let browser
try {
  browser = await chromium.launch({headless: true,
    executablePath: process.env.ANITRACE_CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'})
  for (const [name, module, defaultPort, scripts] of suites) {
    const port = module === 'ui_history_fixture' ? uiPort : defaultPort
    await new Promise((resolve, reject) => {
      const server = net.createServer()
      server.once('error', reject)
      server.listen(port, '127.0.0.1', () => server.close(resolve))
    })
    const factories = {ui_history_fixture: `create_fixture(port=${port})`, ui_h04_fixture: 'create_h04_fixture()',
      ui_h05_fixture: 'create_h05_fixture()', ui_emby_acceptance_fixture: 'create_emby_acceptance_fixture()',
      ui_p5_fixture: 'create_p5_fixture()', ui_media_link_fixture: 'create_media_link_fixture()'}
    const factory = name === 'settings' ? `create_settings_fixture(port=${port})` : factories[module]
    // The old UI fixture's relative artwork is useful for local display but is
    // deliberately outside the production export contract. Serve an HTTPS fake
    // URL from a local file through Playwright, without weakening that contract.
    const code = `import sys; sys.path.insert(0, 'tests'); import httpx\ndef reject(*args, **kwargs): raise AssertionError('Real external HTTP is forbidden')\nhttpx.HTTPTransport.handle_request = reject\nfrom ${module} import *\nfrom app.db.models import Work\napp = ${factory}\nwith app.state.database.sessions.begin() as session:\n    session.get(Work, '6a159d80-58cd-4eab-9fbc-8c918c6c12d8').image_url = 'https://anitrace-fixture.invalid/artwork/bangumi/400602.jpg'\nuvicorn.run(app, host='127.0.0.1', port=${port}, access_log=False)`
    const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith('ANITRACE_')))
    env.UV_CACHE_DIR = '/tmp/anitrace-h06-uv-cache'
    const service = spawn('uv', ['run', '--offline', '--frozen', 'python', '-c', code], {cwd: path.join(root, 'backend'), env, stdio: ['ignore', 'pipe', 'pipe']})
    let log = ''
    service.stdout.on('data', data => {log += data})
    service.stderr.on('data', data => {log += data})
    const context = await browser.newContext({timezoneId: 'Asia/Singapore', acceptDownloads: true, hasTouch: ['episodes', 'collection-latency', 'mobile-search'].includes(name), isMobile: name === 'mobile-search'})
    const external = [], errors = []
    await context.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.hostname === '127.0.0.1' && url.port === String(port)) return route.continue()
      if (url.href === 'https://anitrace-fixture.invalid/artwork/bangumi/400602.jpg') {
        return route.fulfill({path: path.join(root, 'frontend/public/artwork/bangumi/400602.jpg'), contentType: 'image/jpeg'})
      }
      external.push(url.origin); return route.abort()
    })
    const page = await context.newPage()
    page.on('pageerror', error => errors.push(error.message))
    try {
      let ready = false
      for (let attempt = 0; attempt < 100; attempt++) {
        if (service.exitCode !== null) throw new Error(log)
        try {ready = (await fetch(`http://127.0.0.1:${port}/api/v1/health`)).ok} catch {}
        if (ready) break
        await new Promise(resolve => setTimeout(resolve, 100))
      }
      if (!ready) throw new Error('Synthetic fixture did not become ready: ' + log)
      const result = {name, results: []}
      for (const script of scripts) {
        const source = (await readFile(path.join(root, 'scripts', script), 'utf8'))
          .replaceAll("'docs/", `'${output}/`)
          .replaceAll('http://127.0.0.1:18004', `http://127.0.0.1:${uiPort}`)
        const run = new Function('return (' + source + ')')()
        result.results.push({script, result: await run(page)})
        console.log('PASS', name, script)
      }
      if (errors.length || external.length) throw new Error(JSON.stringify({errors, external}))
      result.page_errors = errors; result.external_browser_requests = external
      report.suites.push(result)
    } catch (error) {
      await page.screenshot({path: path.join(output, name + '-failure.png')}).catch(() => {})
      await writeFile(path.join(output, name + '-failure.html'), await page.content())
      throw error
    } finally {
      await context.close()
      service.kill('SIGTERM')
      if (service.exitCode === null) await new Promise(resolve => service.once('exit', resolve))
      await writeFile(path.join(output, name + '-service.log'), log)
    }
  }
  report.passed = true
  for (const file of process.env.ANITRACE_H06_COPY_SCREENSHOTS === 'true' && suites.some(([name]) => name === 'core') ? ['ui-h06-core-desktop.png', 'ui-h06-core-mobile.png', 'ui-h06-core-light.png'] : []) {
    await copyFile(path.join(output, file), path.join(root, 'docs', file))
  }
} catch (error) {
  report.passed = false; report.error = String(error)
  throw error
} finally {
  await browser?.close()
  await writeFile(path.join(output, 'report.json'), JSON.stringify(report, null, 2) + '\n')
  console.log('Evidence:', output)
}
