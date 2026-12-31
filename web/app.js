'use strict'
const $ = (id) => document.getElementById(id)
const bridge = window.eupho
let generation = 0
const pad = (n) => String(n).padStart(2, '0')
const clock = (date) => pad(date.getHours()) + ':' + pad(date.getMinutes())
const key = (d) =>
  [
    String(d.getFullYear()).padStart(4, '0'),
    pad(d.getMonth() + 1),
    pad(d.getDate()),
  ].join('-')
function node(tag, text, cls) {
  const el = document.createElement(tag)
  if (text !== undefined) el.textContent = text
  if (cls) el.className = cls
  return el
}
function color(name) {
  if (['项目讨论', '交谈', '通话'].includes(name)) return 'talk'
  if (['移动', '出行', '步行', '运动'].includes(name)) return 'move'
  if (name === '用餐') return 'meal'
  return 'work'
}
function activity(row) {
  const item = node('details', undefined, color(row.name))
  const summary = node('summary')
  const start = new Date(row.start),
    end = new Date(row.end)
  const mins = Math.round((end - start) / 60000)
  const time = node('time', clock(start))
  time.dateTime = row.start
  time.append(node('small', key(end) === key(start) ? clock(end) : '24:00'))
  const info = node('div')
  info.append(
    node('strong', row.name),
    node('span', mins ? mins + ' 分钟' : '不足 1 分钟', 'duration'),
  )
  info.append(node('small', row.evidence.map((e) => e.source).join(' · ')))
  summary.append(time, info)
  item.append(summary)
  for (const e of row.evidence) {
    const p = node('p')
    p.append(node('b', e.source), node('span', e.details.join(' / ')))
    item.append(p)
  }
  return item
}
function show({ items, scanned, sources = [], engine, remote }, start, end) {
  const modes = {
    llm: '服务器本机模型',
    remote: '远程模型 · ' + (remote?.model || ''),
    fallback: '模型暂不可用或记录过多，已使用规则。可缩短时段后重试',
    unconfigured: '服务器未配置模型，已使用规则',
    rules: '规则推断',
    empty: '无可用记录',
  }
  if (remote && scanned) {
    $('destination').textContent =
      '点击后会将本时段记录的文本片段、类型、标签、相对时间和移动状态发送至 ' +
      remote.endpoint + '（' + remote.model + '）。隐藏摘录不影响发送，调用可能产生费用。'
    $('remote').hidden = false
  }
  const details = $('analysis')
  details.textContent = [modes[engine], sources.length ? '读取类型 · ' + sources.join('、') : '']
    .filter(Boolean).join(' · ')
  details.hidden = !details.textContent
  if (!items.length) {
    $('status').textContent = scanned
      ? '这段时间有记录，但没有足够依据推断活动。'
      : '这段时间没有可分析的记录。请确认已授权相关处理器并完成处理。'
    return
  }
  $('summary').hidden = false
  $('status').textContent =
    items.length + ' 段可能的活动 · 已分析 ' + scanned + ' 条记录'
  const counts = new Map()
  for (const row of items) {
    counts.set(row.name, (counts.get(row.name) || 0) + 1)
    const bar = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
    bar.setAttribute('class', color(row.name))
    bar.setAttribute(
      'x',
      (1000 * (Date.parse(row.start) - start)) / (end - start),
    )
    bar.setAttribute(
      'width',
      Math.max(
        2,
        (1000 * (Date.parse(row.end) - Date.parse(row.start))) / (end - start),
      ),
    )
    bar.setAttribute('height', 24)
    $('chart').append(bar)
  }
  for (let i = 0; i <= 4; i++) {
    const t = new Date(+start + ((end - start) * i) / 4)
    $('ticks').append(node('span', key(t) === key(start) ? clock(t) : '24:00'))
  }
  for (const [name, count] of [['全部', items.length], ...counts]) {
    const btn = node('button', name + ' ' + count)
    btn.onclick = () => {
      for (const b of $('filters').children)
        b.setAttribute('aria-pressed', String(b === btn))
      $('list').replaceChildren(
        ...items
          .filter((r) => name === '全部' || r.name === name)
          .map(activity),
      )
    }
    $('filters').append(btn)
  }
  $('filters').firstChild.click()
}
function clear() {
  ++generation
  for (const id of ['chart', 'list', 'ticks', 'filters'])
    $(id).replaceChildren()
  $('remote').hidden = true
  $('destination').textContent = ''
  $('analysis').hidden = true
  $('analysis').textContent = ''
  $('summary').hidden = true
  $('refresh').disabled = false
  $('status').textContent = '页面已暂停，请刷新。'
}
async function load(remote = false) {
  clear()
  const ticket = generation
  if (!bridge?.call) {
    $('status').textContent = '请在 Eupho 中打开活动时间线。'
    return
  }
  if (!$('date').value || !$('date').validity.valid) {
    $('status').textContent = '请选择有效日期。'
    return
  }
  const period = Number($('period').value)
  const start = new Date($('date').value + 'T12:00:00'),
    end = new Date(start)
  start.setHours(period ? (period - 1) * 6 : 0, 0, 0, 0)
  end.setHours(period ? period * 6 : 24, 0, 0, 0)
  $('status').textContent = remote ? '正在请求远程模型…' : '正在分析记录…'
  $('refresh').disabled = true
  let timer
  try {
    const result = await Promise.race([
      bridge.call(remote ? 'browse_remote' : 'browse', {
        start: start.toISOString(),
        end: end.toISOString(),
      }),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error()), 12000)
      }),
    ])
    if (ticket === generation) show(result, start, end)
  } catch (e) {
    if (ticket !== generation) return
    clear()
    $('status').textContent = [
      'permission-denied',
      'unauthorized',
      'module-disabled',
      'invalidated',
    ].includes(e?.code)
      ? remote
        ? '请在应用详情中授权读取记录、调用模型及指定的外发目标。可刷新后继续使用规则。'
        : '请先登录，在应用详情中允许读取记录，再重新打开。'
      : e?.code === 'input-too-large'
        ? '记录较多，请切换时段查看。'
        : '未能完成分析，请选择较短时段或刷新重试。'
  } finally {
    clearTimeout(timer)
    if (generation === ticket) $('refresh').disabled = false
  }
}
function change(delta) {
  const d =
    delta && $('date').value
      ? new Date($('date').value + 'T12:00:00')
      : new Date()
  d.setDate(d.getDate() + delta)
  $('date').value = key(d)
  load()
}
$('date').onchange = $('period').onchange = $('refresh').onclick = () => load()
$('analyze').onclick = () => load(true)
$('back').onclick = () => change(-1)
$('next').onclick = () => change(1)
$('today').onclick = () => change(0)
bridge?.addEventListener?.('permissionchange', clear)
bridge?.addEventListener?.('beforeclose', clear)
window.addEventListener('pagehide', clear)
bridge?.ready?.()
if (!generation) change(0)
