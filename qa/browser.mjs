import puppeteer from 'puppeteer-core'
import assert from 'node:assert/strict'
import { setTimeout as sleep } from 'node:timers/promises'
// Cross-origin frames need the same scale in Chrome and the emulated viewport.
const deviceScaleFactor = Number(process.env.QA_DPR || 1)
assert([1, 2].includes(deviceScaleFactor))
const browser = await puppeteer.launch({
  channel: 'chrome',
  headless: true,
  args: ['--force-device-scale-factor=' + deviceScaleFactor],
})
const desktop = { width: 1280, height: 800, deviceScaleFactor }
const findings = []
function check(pass, label, detail = '') {
  if (!pass) {
    findings.push(label)
    console.error('FAIL', label, detail)
  }
}
const text = (p, s) => p.$eval(s, (e) => e.innerText)
const visible = (p, s) => p.waitForSelector(s, { visible: true })
const press = async (p, s, key = 'Enter') => {
  await p.focus(s)
  await p.keyboard.press(key)
}
async function layout(p, name) {
  const cdp = await p.createCDPSession()
  await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 2 })
  check(await p.evaluate(() => visualViewport.scale === 2), name + ' pinch zoom')
  await cdp.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 })
  await cdp.detach()
  for (const width of [320, 390, 620, 640, 768, 851, 1024, 1280, 1440]) {
    await p.setViewport({
      width,
      height: width === 640 ? 400 : 800,
      deviceScaleFactor,
    })
    await sleep(100)
    const frame = p.frames().find((f) => f.url() === 'about:srcdoc')
    const dims = await frame.evaluate(() => [innerWidth, innerHeight, devicePixelRatio])
    assert.deepEqual(dims, [
      720,
      await p.$eval('#frame-box iframe', (e) => e.clientHeight),
      deviceScaleFactor,
    ])
    const problems = await p.evaluate(() => {
      const out = []
      if (document.documentElement.scrollWidth > innerWidth + 1)
        out.push('page ' + document.documentElement.scrollWidth)
      for (const e of document.querySelectorAll('button,a,select,textarea,summary,h1,h2,h3')) {
        if (!e.checkVisibility()) continue
        const r = e.getBoundingClientRect(),
          key = e.id || e.getAttribute('aria-label') || e.innerText.slice(0, 20)
        if (r.left < -1 || r.right > innerWidth + 1) {
          const list = e.closest('#tools')
          if (!list || getComputedStyle(list).overflowX !== 'auto') out.push(key + ' outside')
        }
        if (e.matches('button,h1,h2,h3') && e.scrollWidth > e.clientWidth + 2)
          out.push(key + ' overflow')
      }
      return out
    })
    check(!problems.length, name + ' ' + width, problems.slice(0, 6))
  }
  await p.setViewport(desktop)
  console.log(name, '9 widths including 640×400 and 2x pinch, DPR', deviceScaleFactor)
}
async function mcp(p, requests) {
  const url = 'http://127.0.0.1:8912/'
  const identity = await (await fetch(url + 'api/server')).json()
  assert.equal(identity.demo, true, 'Start the built-in demo on port 8912 before running this test.')
  const calls = () =>
    requests.filter((r) => r.url().endsWith('/api/call')).map((r) => JSON.parse(r.postData()))
  const board = async (station) => {
    for (let i = 0; i < 80; i++) {
      const f = p.frames().find((f) => f.url() === 'about:srcdoc')
      if (
        f &&
        (await f.evaluate(() => document.querySelector('#station')?.innerText).catch(() => null)) ===
          station
      )
        return f
      await sleep(60)
    }
    throw Error('Missing station ' + station)
  }
  const replace = async (s, data) => {
    await p.click(s, { clickCount: 3 })
    await p.$eval(s, (e) => e.select())
    await p.keyboard.sendCharacter(data)
    assert.equal(await p.$eval(s, (e) => e.value), data)
  }
  const choose = async (name) => {
    const buttons = await p.$$('#tools button')
    for (const b of buttons)
      if (await b.evaluate((e, n) => e.textContent.includes(n), name)) {
        await b.click()
        return
      }
    throw Error('Missing ' + name)
  }
  await p.goto(url)
  await visible(p, '#frame-box iframe')
  const app = await board('Harbor Exchange')
  assert.deepEqual(
    calls().map((c) => c.name),
    ['departure_board'],
  )
  assert.match(await text(app, '#board'), /08:12/)
  await app.focus('#board summary')
  await p.keyboard.press('Enter')
  await visible(app, '#board li')
  assert.deepEqual(await app.$$eval('#board li', (xs) => xs.map((e) => e.innerText)), [
    '08:12 · Harbor Exchange',
    '08:19 · Glass Market',
    '08:28 · Tide Gardens',
  ])
  assert.equal(calls()[1].name, 'trip_stops')
  assert.equal(calls()[1].caller, 'app')
  await p.select('#theme', 'dark')
  await app.waitForFunction(() => document.documentElement.dataset.theme === 'dark')
  for (const [preset, width] of [
    ['display', 960],
    ['phone', 390],
    ['chat', 720],
  ]) {
    await p.select('#preset', preset)
    await sleep(170)
    const dims = await app.evaluate(() => [
      innerWidth,
      innerHeight,
      document.documentElement.scrollWidth,
    ])
    console.log(preset, dims)
    check(
      dims[0] === width && dims[2] === width && (preset !== 'display' || dims[1] === 540),
      preset + ' size',
      dims,
    )
  }
  assert.equal(calls().length, 2)
  await layout(p, 'mcp')
  await press(p, '#expand')
  await p.waitForSelector('body.expanded')
  await p.keyboard.press('Escape')
  assert.equal(await p.$('body.expanded'), null)
  await p.evaluate(() => {
    const create = URL.createObjectURL
    URL.createObjectURL = (b) => {
      window.blob = b
      return create(b)
    }
    const click = HTMLAnchorElement.prototype.click
    HTMLAnchorElement.prototype.click = function () {
      if (!this.download) return click.call(this)
      window.exported = window.blob.text().then(JSON.parse)
    }
  })
  await press(p, '#about')
  await visible(p, '#guide[open]')
  await p.keyboard.press('Escape')
  await p.focus('#tab-log')
  await p.keyboard.press('ArrowRight')
  check(await p.evaluate(() => document.activeElement.id === 'tab-result'), 'tabs keyboard')
  for (const name of ['result', 'lint', 'log']) {
    await press(p, '#tab-' + name)
    await visible(p, '#' + name)
    assert.deepEqual(
      await p.$$eval('[role=tabpanel]', (a) => a.filter((e) => e.checkVisibility()).map((e) => e.id)),
      [name],
    )
    if (name === 'result') assert.match(await text(p, '#result'), /Harbor Exchange/)
    if (name === 'lint')
      await p.waitForFunction(() => /pass|0 errors/i.test(document.querySelector('#lint').innerText))
    if (name === 'log') assert.match(await text(p, '#log'), /initialize/)
    await p.evaluate(() => {
      window.exported = null
    })
    await p.click('#save')
    const saved = await p.evaluate(() => window.exported)
    if (name === 'lint') assert.equal(saved.ok, true)
    if (name === 'result') assert.equal(saved.structuredContent.station, 'Harbor Exchange')
    if (name === 'log') assert(Array.isArray(saved) && saved.length >= 5)
  }
  await replace('#args', '{"id":9007199254740993}')
  await p.click('#run')
  assert.match(await text(p, '#call-status'), /safe range/)
  assert.equal(calls().length, 2)
  await replace('#args', '{')
  await p.click('#run')
  assert.match(await text(p, '#call-status'), /JSON/i)
  assert.equal(calls().length, 2)
  await p.click('#reset')
  JSON.parse(await p.$eval('#args', (e) => e.value))
  await replace('#args', '{"station":"Unknown"}')
  await p.click('#run')
  await p.waitForFunction(() =>
    /station/i.test(document.querySelector('#call-status.error')?.innerText || ''),
  )
  await replace('#args', '{"station":"Cobalt Pier"}')
  await p.click('#format')
  await p.focus('#args')
  await p.keyboard.down('Control')
  await p.keyboard.press('Enter')
  await p.keyboard.up('Control')
  await p.waitForFunction(() => document.querySelector('#result').textContent.includes('08:34'))
  const second = await board('Cobalt Pier')
  assert.match(await text(second, '#board'), /08:34/)
  await choose('trip_stops')
  check(await p.$eval('#run', (e) => e.disabled || !e.checkVisibility()), 'app-only UI')
  await replace('#search', 'none here')
  await visible(p, '#empty-tools')
  await replace('#search', 'list_stations')
  await choose('list_stations')
  await p.click('#run')
  await p.waitForFunction(() => document.querySelector('#result').textContent.includes('"stations"'))
  assert.equal(await p.$('#frame-box iframe'), null)
  await p.click('#tab-result')
  assert.match(await text(p, '#result'), /Harbor Exchange/)
  console.log(
    'Preview passed demo, stops, theme, expand, panels, lint, export blobs, JSON and station errors, keyboard call, search, plain result',
  )
  const info = await (await fetch(url + 'api/server')).json()
  info.demo = false
  info.tools.reverse()
  await p.setRequestInterception(true)
  p.on('request', async (r) => {
    if (r.url() === url + 'api/server')
      return r.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(info) })
    if (r.url() === url + 'api/call') await sleep(350)
    await r.continue()
  })
  const before = calls().length
  await p.reload()
  await visible(p, '#tools button')
  await sleep(500)
  assert.equal(calls().length, before)
  assert.equal(await text(p, '#tool-name'), 'departure_board')
  assert.match(await p.$eval('#tools button.on', (e) => e.textContent), /departure_board/)
  await choose('departure_board')
  await p.click('#run')
  await choose('list_stations')
  await sleep(650)
  assert.equal(await text(p, '#tool-name'), 'list_stations')
  assert.equal(calls().length, before + 1)
  {
    check(!(await p.$('#frame-box iframe')), 'superseded view')
    check(!/08:12/.test(await p.$eval('#result', (e) => e.textContent)), 'superseded result')
  }
  console.log('Non-demo, delayed response checked')

  // Hold the app's acknowledgement until the host changes both controls.
  p.removeAllListeners('request')
  p.on('request', async (r) => {
    if (r.url().startsWith(url + 'api/resource?')) {
      const resource = await (await fetch(r.url())).json()
      const ack = "notify('ui/notifications/initialized');"
      assert(resource.text.includes(ack))
      resource.text = resource.text.replace(ack, 'window.ack = () => {' + ack + '};')
      return r.respond({ contentType: 'application/json', body: JSON.stringify(resource) })
    }
    return r.continue()
  })
  await p.reload()
  await p.waitForFunction(() => document.querySelector('#log').textContent.includes('ui/initialize'))
  const view = p.frames().find((f) => f.url() === 'about:srcdoc')
  await view.waitForFunction(() => !!window.ack)
  await p.select('#theme', 'dark')
  await p.select('#preset', 'phone')
  await view.evaluate(() => window.ack())
  await view.waitForFunction(
    async () =>
      document.documentElement.dataset.theme === 'dark' &&
      (await connection).hostContext.containerDimensions.width === 390,
  )
  console.log('Updated context received on delayed initialization')
}
try {
  const p = await browser.newPage()
  const requests = []
  p.setDefaultTimeout(15000)
  await p.setViewport(desktop)
  p.on('request', (r) => requests.push(r))
  p.on('pageerror', (e) => check(false, 'page error', e.message))
  await mcp(p, requests)
  await p.close()
  assert.deepEqual(findings, [])
} finally {
  await browser.close()
}
