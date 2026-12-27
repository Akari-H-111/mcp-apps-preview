'use strict'
// MCP Apps Preview: a local development host (SEP-1865, 2026-01-26).
;(function () {
  const $ = (id) => document.getElementById(id)
  const el = (tag, cls, text) => {
    const n = document.createElement(tag)
    if (cls) n.className = cls
    if (text != null) n.textContent = text
    return n
  }
  const state = { server: null, tool: null, frame: null, view: null, origin: sandboxOrigin() }
  const PRESETS = { chat: { width: 720 }, display: { width: 960, height: 540 }, phone: { width: 390 } }
  const THEMES = {
    light: {
      '--color-background-primary': '#ffffff',
      '--color-background-secondary': '#f5f6f8',
      '--color-text-primary': '#16181d',
      '--color-text-secondary': '#667085',
      '--color-border-primary': '#e3e6eb',
    },
    dark: {
      '--color-background-primary': '#12151b',
      '--color-background-secondary': '#1b2029',
      '--color-text-primary': '#eef1f6',
      '--color-text-secondary': '#a3abbb',
      '--color-border-primary': '#2b3240',
    },
  }

  function sandboxOrigin() {
    const other = location.hostname === 'localhost' ? '127.0.0.1' : 'localhost'
    return `${location.protocol}//${other}${location.port ? ':' + location.port : ''}`
  }
  async function api(path, body) {
    const response = await fetch(
      path,
      body
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
        : undefined,
    )
    let data
    try {
      data = await response.json()
    } catch {
      throw Error('Expected a JSON response (HTTP ' + response.status + ').')
    }
    if (!response.ok) throw new Error(data.error || 'HTTP ' + response.status)
    return data
  }
  let epoch = 0,
    lintEpoch = 0,
    activeTab = 'log',
    lastHeight = 160,
    timer
  const drafts = new Map()
  const exportsByTab = { log: [], result: null, lint: null }
  const pretty = (value) => JSON.stringify(value, null, 2)
  function actions() {
    $('clear-log').hidden = activeTab !== 'log'
    $('save').disabled = activeTab === 'log' ? !exportsByTab.log.length : exportsByTab[activeTab] == null
  }
  function log(direction, message, note = '') {
    const label = String(message.method || (message.error ? 'error #' : 'result #') + message.id).slice(
      0,
      160,
    )
    const name = { in: 'View → Host', out: 'Host → View', err: 'Error', info: 'Host' }[direction]
    const detail = message.params ?? message.result ?? message.error
    let body = ''
    if (message.method === 'ui/notifications/sandbox-resource-ready') body = 'View document sent'
    else if (detail != null) {
      try {
        body = pretty(detail) ?? ''
      } catch {
        body = 'Message could not be displayed as JSON.'
      }
    }
    const summary = body.length > 4096 ? body.slice(0, 4096) + '… [truncated]' : body
    const time = new Date().toISOString()
    note = String(note).slice(0, 512)
    const li = el('li', direction),
      row = el('details'),
      title = el('summary')
    title.append(
      el('time', null, time.slice(11, 23)),
      el('span', 'direction', name),
      el('b', null, label),
      el('span', null, note),
    )
    row.append(title, el('pre', null, summary || note || 'No payload'))
    li.append(row)
    $('log').prepend(li)
    const events = exportsByTab.log
    events.push({ time, direction, method: label, note, summary })
    if (events.length > 200) {
      events.shift()
      $('log').lastElementChild.remove()
    }
    $('log-count').textContent = events.length
    actions()
  }

  // ---------- example arguments from a JSON Schema ----------
  function example(schema) {
    if (!schema || typeof schema !== 'object') return null
    if ('default' in schema) return schema.default
    if (schema.examples && schema.examples.length) return schema.examples[0]
    if (schema.enum?.length) return schema.enum[0]
    if (schema.const !== undefined) return schema.const
    const options = schema.anyOf || schema.oneOf
    if (Array.isArray(options)) return example(options.find((o) => o && o.type !== 'null') || options[0])
    switch (schema.type) {
      case 'object': {
        const out = {}
        for (const [key, prop] of Object.entries(schema.properties || {})) {
          if (prop && typeof prop === 'object' && 'default' in prop) out[key] = prop.default
        }
        for (const key of Array.isArray(schema.required) ? schema.required : [])
          out[key] = example(schema.properties?.[key])
        return out
      }
      case 'array':
        return schema.minItems ? [example(schema.items)] : []
      case 'string':
        return ''
      case 'integer':
      case 'number':
        return schema.minimum || 0
      case 'boolean':
        return false
      default:
        return null
    }
  }

  // ---------- view lifecycle ----------
  function context() {
    const preset = PRESETS[$('preset').value],
      theme = $('theme').value
    return {
      theme,
      displayMode: 'inline',
      availableDisplayModes: ['inline'],
      platform: 'web',
      locale: navigator.language,
      timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      userAgent: 'mcp-apps-preview',
      containerDimensions: preset.height
        ? { width: preset.width, height: preset.height }
        : { width: preset.width, maxHeight: 4000 },
      deviceCapabilities: { touch: false, hover: true },
      styles: { variables: THEMES[theme] },
      toolInfo: state.view ? { tool: state.view.tool } : undefined,
    }
  }
  function post(message) {
    if (!state.frame) return
    log('out', message)
    state.frame.contentWindow.postMessage(message, state.origin)
  }
  async function render(tool, args, result, ticket) {
    const resource = await api('/api/resource?uri=' + encodeURIComponent(tool.ui))
    if (ticket !== epoch) return
    const box = $('frame-box')
    const frame = document.createElement('iframe')
    frame.setAttribute('sandbox', 'allow-scripts allow-same-origin')
    frame.setAttribute('title', `${tool.name} view`)
    frame.src = state.origin + '/sandbox.html'
    box.replaceChildren(frame)
    state.frame = frame
    state.view = {
      tool: { name: tool.name, description: tool.description, inputSchema: tool.inputSchema },
      args,
      result,
      resource,
      initialized: false,
    }
    applyPreset()
    $('view-state').textContent = 'Waiting for app'
    timer = setTimeout(() => {
      if (ticket === epoch && !state.view?.initialized) {
        $('view-state').textContent = 'No handshake after 8 s'
        log('err', { method: 'ui/initialize' }, 'No initialization notification yet')
      }
    }, 8000)
  }
  function fit() {
    const stage = $('stage'),
      dims = PRESETS[$('preset').value],
      box = $('frame-box')
    const space = Math.max(1, stage.clientWidth - parseFloat(getComputedStyle(stage).paddingLeft) * 2)
    const scale = Math.min(1, space / dims.width)
    const height = dims.height || lastHeight
    box.style.width = dims.width + 'px'
    box.style.transform = state.frame ? 'scale(' + scale + ')' : ''
    if (state.frame) state.frame.style.height = height + 'px'
    $('scale').style.width = state.frame ? dims.width * scale + 'px' : ''
    $('scale').style.height = state.frame ? height * scale + 'px' : ''
    $('dimensions').textContent = state.frame
      ? dims.width + ' × ' + Math.round(height) + ' · ' + Math.round(100 * scale) + '%'
      : ''
  }
  function applyPreset() {
    fit()
    if (state.view?.initialized)
      post({ jsonrpc: '2.0', method: 'ui/notifications/host-context-changed', params: context() })
  }
  new ResizeObserver(fit).observe($('stage'))
  window.addEventListener('message', async (event) => {
    if (!state.frame || event.source !== state.frame.contentWindow || event.origin !== state.origin) return
    const msg = event.data
    if (!msg || msg.jsonrpc !== '2.0') return
    const source = state.frame
    const send = (payload) => {
      if (source === state.frame) post(payload)
    }
    log('in', msg)
    const reply = (result) => send({ jsonrpc: '2.0', id: msg.id, result })
    const fail = (message, code) =>
      send({ jsonrpc: '2.0', id: msg.id, error: { code: code || -32000, message } })
    const view = state.view
    switch (msg.method) {
      case 'ui/notifications/sandbox-proxy-ready': {
        const meta = (view.resource._meta && view.resource._meta.ui) || {}
        const html =
          view.resource.text != null
            ? view.resource.text
            : new TextDecoder().decode(
                Uint8Array.from(atob(view.resource.blob || ''), (c) => c.charCodeAt(0)),
              )
        post({
          jsonrpc: '2.0',
          method: 'ui/notifications/sandbox-resource-ready',
          params: { html, csp: meta.csp || {}, permissions: meta.permissions || {} },
        })
        break
      }
      case 'ui/initialize':
        view.initialPreset = $('preset').value
        view.initialTheme = $('theme').value
        reply({
          protocolVersion: '2026-01-26',
          hostInfo: { name: 'mcp-apps-preview', version: (state.server || {}).version || '0' },
          hostCapabilities: { serverTools: {}, serverResources: {}, logging: {}, openLinks: {} },
          hostContext: context(),
        })
        break
      case 'ui/notifications/initialized':
        if (view.initialized) return
        clearTimeout(timer)
        $('view-state').textContent = 'App ready'
        $('view-state').className = 'ok'
        view.initialized = true
        // A user can change the preview while the app is starting.
        if (view.initialPreset !== $('preset').value || view.initialTheme !== $('theme').value) applyPreset()
        post({ jsonrpc: '2.0', method: 'ui/notifications/tool-input', params: { arguments: view.args } })
        post({ jsonrpc: '2.0', method: 'ui/notifications/tool-result', params: view.result })
        break
      case 'ui/notifications/size-changed':
        if (Number.isFinite(msg.params?.height) && msg.params.height > 0) {
          lastHeight = Math.min(4000, msg.params.height)
          fit()
        }
        break
      case 'tools/call':
        try {
          reply(
            await api('/api/call', {
              name: msg.params && msg.params.name,
              arguments: (msg.params && msg.params.arguments) || {},
              caller: 'app',
            }),
          )
        } catch (error) {
          if (source !== state.frame) return
          log('err', { method: 'tools/call' }, error.message)
          fail(error.message)
        }
        break
      case 'resources/read':
        try {
          reply({
            contents: [await api('/api/resource?uri=' + encodeURIComponent((msg.params || {}).uri || ''))],
          })
        } catch (error) {
          fail(error.message)
        }
        break
      case 'ui/open-link':
        if (/^https:\/\//.test((msg.params || {}).url || '')) {
          window.open(msg.params.url, '_blank', 'noopener')
          reply({})
        } else fail('Only https links')
        break
      case 'ui/request-display-mode':
        reply({ mode: 'inline' })
        break
      case 'ui/message':
      case 'ui/update-model-context':
      case 'ping':
        reply({})
        break
      case 'notifications/message':
        break
      default:
        if (msg.id !== undefined && msg.method) fail('Method not supported: ' + msg.method, -32601)
    }
  })

  function resetView(text) {
    clearTimeout(timer)
    state.frame = null
    state.view = null
    lastHeight = 160
    $('frame-box').replaceChildren(el('p', 'empty', text))
    $('view-state').className = ''
    $('view-state').textContent = 'No view'
    fit()
  }
  function status(message, isError = false) {
    $('call-status').textContent = message
    $('call-status').className = isError ? 'error' : ''
  }
  function resetResult() {
    $('result').textContent = 'No result yet.'
    exportsByTab.result = null
    actions()
  }
  function readArgs() {
    const data = JSON.parse($('args').value, (_, value) => {
      if (typeof value === 'number' && (!Number.isFinite(value) || Math.abs(value) > Number.MAX_SAFE_INTEGER))
        throw Error('Number outside the safe range. Use a string for a large ID if the schema permits.')
      return value
    })
    if (!data || typeof data !== 'object' || Array.isArray(data)) throw Error('Use a JSON object such as {}.')
    return data
  }
  function invalid(e) {
    $('args').setAttribute('aria-invalid', 'true')
    status(e instanceof SyntaxError ? 'Check the JSON near ' + e.message.slice(0, 140) : e.message, true)
    $('args').focus()
  }
  function initial(tool) {
    const args = example(tool.inputSchema)
    return pretty(args && typeof args === 'object' && !Array.isArray(args) ? args : {})
  }
  function select(tool, button) {
    if (state.tool === tool) return
    epoch++
    if (state.tool) drafts.set(state.tool.name, $('args').value)
    state.tool = tool
    for (const b of $('tools').querySelectorAll('button')) {
      b.classList.toggle('on', b === button)
      b.setAttribute('aria-pressed', b === button)
    }
    const allowed = tool.visibility.includes('model')
    $('call-form').hidden = false
    $('tool-name').textContent = tool.name
    $('tool-desc').textContent = tool.description || 'No description supplied.'
    $('args').value = drafts.get(tool.name) ?? initial(tool)
    $('args').removeAttribute('aria-invalid')
    $('schema').textContent = pretty(tool.inputSchema)
    const enumFields = Object.entries(tool.inputSchema?.properties || {}).filter(
      ([, spec]) =>
        Array.isArray(spec?.enum) &&
        spec.enum.length > 1 &&
        spec.enum.length <= 12 &&
        spec.enum.every((v) => typeof v === 'string'),
    )
    $('choices').replaceChildren()
    if (allowed)
      for (const [name, spec] of enumFields) {
        const group = el('fieldset'),
          legend = el('legend', null, spec.title || name)
        group.append(legend)
        for (const val of spec.enum) {
          const option = el('button', null, val)
          option.type = 'button'
          option.dataset.key = name
          option.addEventListener('click', () => {
            try {
              $('args').value = pretty({ ...readArgs(), [name]: val })
              $('args').oninput()
            } catch (error) {
              invalid(error)
            }
          })
          group.append(option)
        }
        $('choices').append(group)
      }
    updateChoices()
    $('definition').textContent = pretty({ name: tool.name, visibility: tool.visibility, view: tool.ui })
    for (const id of ['run', 'args', 'reset', 'format']) $(id).disabled = !allowed
    const info = allowed
      ? 'Run the tool to inspect its response.'
      : 'App only. Use this tool from its linked view.'
    status(allowed ? '' : info)
    resetView(info)
    resetResult()
  }
  function updateChoices() {
    let args
    try {
      args = readArgs()
    } catch {
      args = null
    }
    for (const btn of $('choices').querySelectorAll('button')) {
      btn.setAttribute('aria-pressed', String(args?.[btn.dataset.key] === btn.textContent))
    }
  }
  $('args').oninput = () => {
    updateChoices()
    $('args').removeAttribute('aria-invalid')
    if (!$('run').disabled) status('Draft changed · Run to update')
  }
  $('reset').onclick = () => {
    $('args').value = initial(state.tool)
    $('args').oninput()
  }
  $('format').onclick = () => {
    try {
      $('args').value = pretty(readArgs())
      $('args').oninput()
    } catch (e) {
      invalid(e)
    }
  }
  $('call-form').onsubmit = async (event) => {
    event.preventDefault()
    const tool = state.tool
    if (!tool?.visibility.includes('model') || $('run').disabled) return
    let args
    try {
      args = readArgs()
    } catch (e) {
      invalid(e)
      return
    }
    const ticket = ++epoch,
      start = performance.now()
    $('run').disabled = true
    const draft = $('args').value
    status('Running…')
    resetView('Waiting for ' + tool.name + '…')
    resetResult()
    log('info', { method: 'tools/call', params: { name: tool.name, arguments: args } }, tool.name)
    try {
      const result = await api('/api/call', { name: tool.name, arguments: args, caller: 'host' })
      if (ticket !== epoch) return
      exportsByTab.result = result
      $('result').textContent = pretty(result)
      actions()
      const elapsed = Math.round(performance.now() - start) + ' ms'
      status((result.isError ? 'Tool error · ' : 'Returned in ') + elapsed, !!result.isError)
      log(result.isError ? 'err' : 'info', { method: tool.name, result }, elapsed)
      if (tool.ui) await render(tool, args, result, ticket)
      else {
        resetView('This tool returns data without an app view. See Result below.')
        tab('result')
      }
    } catch (e) {
      if (ticket !== epoch) return
      const message = (exportsByTab.result ? 'View failed. Result retained. ' : 'Call failed. ') + e.message
      status(message, true)
      resetView(message)
      log('err', { method: tool.name }, message)
    } finally {
      if (ticket === epoch) {
        $('run').disabled = false
        if ($('args').value !== draft) $('call-status').append(' · Draft changed')
      }
    }
  }
  async function loadLint() {
    const id = ++lintEpoch,
      box = $('lint')
    exportsByTab.lint = null
    actions()
    box.textContent = 'Checking server…'
    try {
      const r = await api('/api/lint')
      if (id !== lintEpoch) return
      exportsByTab.lint = r
      actions()
      box.replaceChildren(
        el(
          'p',
          'sum ' + (r.ok ? 'ok' : 'error'),
          (r.ok ? 'Passed' : 'Failed') +
            ' · ' +
            r.counts.error +
            ' errors · ' +
            r.counts.warning +
            ' warnings · ' +
            r.counts.info +
            ' notes',
        ),
      )
      for (const f of r.findings)
        box.append(el('div', 'f ' + f.severity, [f.rule, f.subject, f.message].join(' · ')))
    } catch (e) {
      if (id === lintEpoch) box.textContent = 'Could not check server. ' + e.message
    }
  }
  const tabs = ['log', 'result', 'lint']
  function tab(name) {
    activeTab = name
    for (const t of tabs) {
      $(t).hidden = t !== name
      $('tab-' + t).setAttribute('aria-selected', t === name)
      $('tab-' + t).tabIndex = t === name ? 0 : -1
    }
    actions()
    if (name === 'lint') loadLint()
  }
  tabs.forEach((name, i) => {
    const btn = $('tab-' + name)
    btn.onclick = () => tab(name)
    btn.onkeydown = (e) => {
      const target = { ArrowRight: (i + 1) % 3, ArrowLeft: (i + 2) % 3, Home: 0, End: 2 }[e.key]
      if (target == null) return
      e.preventDefault()
      tab(tabs[target])
      $('tab-' + tabs[target]).focus()
    }
  })
  tab('log')
  $('clear-log').onclick = () => {
    exportsByTab.log = []
    $('log').replaceChildren()
    $('log-count').textContent = '0'
    actions()
  }
  $('save').onclick = () => {
    const data = exportsByTab[activeTab]
    if (data == null) return
    const a = el('a')
    a.href = URL.createObjectURL(new Blob([pretty(data)], { type: 'application/json' }))
    a.download = 'mcp-' + activeTab + '.json'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  }
  $('preset').onchange = applyPreset
  $('theme').onchange = applyPreset
  $('expand').onclick = () => {
    const on = document.body.classList.toggle('expanded')
    $('expand').title = on ? 'Exit expanded view' : 'Expand preview'
    $('expand').setAttribute('aria-label', $('expand').title)
    $('expand').setAttribute('aria-pressed', on)
    for (const part of document.querySelectorAll('header,.rail,.inspector,.console')) part.inert = on
  }
  $('about').onclick = () => $('guide').showModal()
  document.addEventListener('keydown', (e) => {
    if ($('guide').open) return
    if (e.key === 'Escape' && document.body.classList.contains('expanded')) $('expand').click()
    if (e.key === '?' && !e.target.matches('textarea,input')) $('about').click()
    if (
      e.key === 'Enter' &&
      (e.metaKey || e.ctrlKey) &&
      !$('call-form').hidden &&
      !document.body.classList.contains('expanded')
    ) {
      e.preventDefault()
      $('call-form').requestSubmit()
    }
  })
  $('search').oninput = () => {
    const term = $('search').value.trim().toLowerCase()
    for (const item of $('tools').children) item.hidden = !item.textContent.toLowerCase().includes(term)
    $('empty-tools').hidden = !!$('tools').querySelector('li:not([hidden])')
    $('empty-tools').textContent = term ? 'No matching tools.' : 'No tools available.'
  }
  async function connect() {
    $('reload').disabled = true
    ++epoch
    ++lintEpoch
    resetView('Loading tools…')
    resetResult()
    $('server').textContent = 'Connecting…'
    $('server').className = ''
    $('call-form').hidden = true
    $('tools').replaceChildren()
    $('total').textContent = '–'
    $('server-info').replaceChildren()
    $('search').value = ''
    $('empty-tools').hidden = true
    $('lint').replaceChildren()
    exportsByTab.lint = null
    tab('log')
    state.tool = null
    state.server = null
    try {
      const info = await api('/api/server')
      state.server = info
      const name = info.server?.name || 'MCP server'
      $('server').textContent = name + (info.demo ? ' · Demo' : '')
      $('server').title = info.demo ? 'Built-in demo' : name
      $('server').className = 'ok'
      $('server-info').append(
        el('b', null, name),
        el('div', null, 'Protocol ' + info.protocol),
        el('div', null, info.demo ? 'Local sample data' : 'Development connection'),
      )
      $('total').textContent = info.tools.length
      const first =
        info.tools.find((t) => t.ui && t.visibility.includes('model')) ||
        info.tools.find((t) => t.visibility.includes('model')) ||
        info.tools[0]
      for (const tool of info.tools) {
        const button = el('button'),
          li = el('li'),
          text = el('span', 'tool-text', tool.title || tool.name)
        if (tool.title && tool.title !== tool.name) text.append(el('small', null, tool.name))
        const icon = el('span', 'tool-icon')
        icon.setAttribute('aria-hidden', 'true')
        const d = tool.ui ? 'M3 4h14v12H3zM3 8h14' : 'm10 2 8 8-8 8-8-8Z'
        icon.innerHTML =
          '<svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><path d="' +
          d +
          '"/></svg>'
        button.append(icon, text)
        if (!tool.visibility.includes('model')) button.append(el('span', 'tag app', 'App only'))
        else if (tool.ui) button.append(el('span', 'tag', 'View'))
        button.onclick = () => select(tool, button)
        li.append(button)
        $('tools').append(li)
        if (tool === first) select(tool, button)
      }
      $('search').oninput()
      if (!first) resetView('No tools found. Reload after adding a tool.')
      if (info.demo === true && first?.name === 'departure_board' && !drafts.has(first.name))
        $('call-form').requestSubmit()
    } catch (e) {
      $('server').textContent = 'Disconnected'
      resetView('Could not connect. ' + e.message)
      log('err', { method: 'Connect' }, e.message)
    } finally {
      $('reload').disabled = false
    }
  }
  $('reload').onclick = () => {
    if (state.tool) drafts.set(state.tool.name, $('args').value)
    connect()
  }
  if (innerWidth < 640) $('preset').value = 'phone'
  if (!/Mac|iPhone|iPad/.test(navigator.platform)) $('run').querySelector('kbd').textContent = 'Ctrl ↵'
  window.__preview = { state, example }
  connect()
})()
