async function capture(p, plan, patch) {
  const lineups = [], contrasts = [], skipped = []
  const fail = message => { throw new Error(message) }
  const metrics = (label, count, first, top3, rank) => {
    if (!/^\d+$|^\d{1,3}(,\d{3})+$/.test(count)) fail(`${label} 的场次无效`)
    const [n, f, t, r] = [count.replaceAll(',', ''), first, top3, rank].map(Number)
    if (!(Number.isSafeInteger(n) && n > 0 && 0 <= f && f <= t && t <= 100 && 1 <= r && r <= 6))
      fail(`${label} 的场次、登顶率、前三率或平均名次无效`)
    return [n, f, t, r]
  }
  const wait = async (label, check, delay = 1000) => {
    for (let i = 0; i < 40; i++) {
      await new Promise(resolve => setTimeout(resolve, i ? 300 : delay))
      const result = await check()
      if (result) return result
    }
    fail(`等待超时，请检查统计范围和页面内容：${label}`)
  }
  const read = cards => p.evaluate(cards => {
    const body = document.body.innerText
    const mode = document.querySelector('.statistics-game-type-select button[aria-pressed=true]')
    if (mode?.innerText.trim() !== '万象大赛' || !/版本：S2\s+最近 7 天\s+来源：顶尖棋手(?:\s|$)/.test(body)) return null
    const visible = selector => [...document.querySelectorAll(selector)].filter(x => x.offsetWidth)
    if (cards) return visible('.lineups-card__title').slice(0, 10).map(title => {
      let card = title.parentElement
      while (card && !card.querySelector('.lineups-unit')) card = card.parentElement
      const heroes = [...(card?.querySelectorAll('.lineups-unit span') || [])]
        .map(x => x.innerText.trim()).filter(x => /\p{Script=Han}/u.test(x))
      return {name: title.innerText.trim(), heroes, text: card?.innerText || ''}
    })
    const summary = body.match(/场次\s+([\d,]+)\s+⌘\s+平均名次\s+([\d.]+)\s+♕\s+登顶率\s+([\d.]+)%\s+♜\s+前三率\s+([\d.]+)%/)
    const rows = visible('.result-filter-option').flatMap(x => {
      const row = x.closest('tr')?.innerText.trim().split(/\s+/)
      return row?.length === 7 && row[0] === x.innerText.trim() ? [row] : []
    })
    if (!summary || !rows.length) return null
    const state = new URL(location.href).searchParams.get('state')
    return {summary: summary.slice(1), filters: body.slice(0, summary.index), rows, state}
  }, cards)

  await p.goto('https://www.datawxq.com/lineups')
  const cards = await wait('热门阵容前十', async () => {
    const list = await read(true)
    return list?.length === 10 && list.every(c => c.text.includes('平均名次')) && list
  })
  const lineupsAt = new Date().toISOString()
  for (const {name, heroes, text} of cards) {
    const [, size, count] = text.match(/(\d+)\s*人阵容\s*·\s*([\d,]+)\s*场/) || []
    if (!name || !heroes.length || +size !== heroes.length || new Set(heroes).size !== heroes.length || lineups.some(x => x.name === name))
      fail(`阵容标题或英雄列表异常：${name}`)
    const [, top, first, rank] = text.match(/前三率\s+([\d.]+)%\s+登顶率\s+([\d.]+)%\s+平均名次\s+([\d.]+)/) || []
    lineups.push({name, heroes, metrics: metrics(name, count, first, top, rank)})
  }

  let last
  const settle = async (core, excluded = '') => {
    let previous
    last = await wait(`检索 ${core.join('、') || '清空'} ${excluded && '排除' + excluded}`, async () => {
      const page = await read(false)
      if (!page) return false
      const {state, filters, summary: [count, rank, first, top]} = page
      if (core.length && !state) return false
      if (state) {
        let version
        try { version = JSON.parse(Buffer.from(state, 'base64url').toString()).version }
        catch { fail('无法解析检索器版本') }
        if (!patch || version !== patch) fail(`检索器版本 ${version} 与 ${patch} 不符`)
      }
      page.stats = metrics('检索汇总', count, first, top, rank)
      if (last && (core.length ? page.stats[0] >= last.stats[0] : page.stats[0] <= last.stats[0])) return false
      const tokens = filters.split(/[\s×：:、]+/)
      if (!core.every(n => tokens.includes(n)) || (!core.length && last?.active.some(n => tokens.includes(n)))) return false
      if (excluded && !filters.split('排除').slice(1).join(' ').split(/[\s×：:、]+/).includes(excluded)) return false
      page.active = core.concat(excluded || [])
      if (!excluded && last && JSON.stringify(last.rows) === JSON.stringify(page.rows)) return false
      const key = JSON.stringify([page.summary, page.rows, state])
      if (key === previous) return page
      previous = key
    }, 1300)
  }
  const action = kind => p.evaluate(kind => {
    const button = document.querySelector('.condition-action-button--' + kind)
    if (!button || button.disabled) throw new Error(`筛选按钮不可用：${kind}`)
    button.click()
  }, kind)
  const pick = (name, exclude = false) => wait(`选择英雄 ${name}`, () => p.evaluate(({name, exclude}) => {
    const selector = exclude ? '[role=option]' : '.result-filter-option'
    const matches = [...document.querySelectorAll(selector)].filter(x => {
      const text = x.innerText.trim()
      if (!x.offsetWidth || text.includes('天赋')) return false
      if (exclude) return text.split(/\s+/)[0] === name && text.includes('英雄')
      return text === name && x.closest('tr')?.innerText.trim().split(/\s+/).length === 7
    })
    if (matches.length !== 1) return false
    matches[0].click()
    return true
  }, {name, exclude}), exclude ? 600 : 100)
  await p.goto('https://www.datawxq.com/explorer')
  await settle([])
  for (const {core, partner} of plan) {
    const names = [...core, partner]
    if (![1, 2].includes(core.length) || new Set(names).size !== names.length) fail('核心或搭档无效')
    if (!lineups.some(team => names.every(n => team.heroes.includes(n)))) {
      skipped.push({core, partner, reason: '组合未出现在前十阵容'})
      continue
    }
    if (contrasts.length) {
      await action('clear')
      await settle([])
    }
    for (const [i, name] of core.entries()) {
      await pick(name)
      await settle(core.slice(0, i + 1))
    }
    const [row, duplicate] = last.rows.filter(([name]) => name === partner)
    if (!row || duplicate || !row.slice(5).every(v => /^[\d.]+%$/.test(v)))
      fail(`搭档结果行异常：${partner}`)
    const present = metrics(partner, row[1], row[5].slice(0, -1), row[6].slice(0, -1), row[3])
    const presentAt = new Date().toISOString()
    await action('exclude')
    await wait(`排除输入框 ${partner}`, () => p.evaluate(n => {
      const input = [...document.querySelectorAll('.condition-search input')].filter(x => x.offsetWidth).at(-1)
      if (!input) return false
      input.focus()
      input.value = n
      input.dispatchEvent(new Event('input', {bubbles: true}))
      return true
    }, partner), 350)
    await pick(partner, true)
    await settle(core, partner)
    contrasts.push({core, partner, present, absent: last.stats,
      present_at: presentAt, absent_at: new Date().toISOString()})
  }
  if (!last.state) {
    const name = lineups[0].heroes[0]
    await pick(name)
    await settle([name])
  }
  return {season: 'S2', mode: '万象大赛', segment: '顶尖棋手', days: 7, lineups_at: lineupsAt, lineups, contrasts, skipped}
}
