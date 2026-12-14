const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const {runInNewContext} = require('node:vm')
const test = require('node:test')

const capture = runInNewContext(readFileSync(`${__dirname}/dom.js`, 'utf8') + '\ncapture', {
  Buffer, URL, setTimeout: fn => fn()
})

function fixture(patch, stale = false) {
  const heroes = ['貂蝉', '蔡文姬', '吕布']
  const core = []
  let excluded = false
  return {
    async goto() {},
    async evaluate(fn, arg) {
      if (arg === true) return Array.from({length: 10}, (_, i) => ({
        name: `模拟阵容${i}`, heroes, text: '3 人阵容 · 100 场 · 2 种变阵\n前三率\n60%\n登顶率\n30%\n平均名次\n3.00'
      }))
      if (arg === false) {
        const n = stale ? 30000 : excluded ? 5506 : [30000, 16728, 12072][core.length]
        return {
          state: Buffer.from(JSON.stringify({version: patch})).toString('base64url'),
          summary: [String(n), '3.75', '18.9', '42.0'],
          filters: core.join('\n') + (excluded ? '\n排除条件\n吕布' : ''),
          rows: heroes.map(h => [h, h === '吕布' ? '6586' : String(n), '303', '2.42', '-', '40.1%', '75.5%'])
        }
      }
      if (arg === 'clear') {
        core.length = 0
        excluded = false
      } else if (arg.exclude) excluded = true
      else if (arg.name) core.push(arg.name)
      return true
    }
  }
}

const plan = [{core: ['貂蝉', '蔡文姬'], partner: '吕布'}, {core: ['周瑜'], partner: '瑶'}]

test('双核心含排对照和未入榜跳过', async () => {
  const stats = JSON.parse(JSON.stringify(await capture(fixture('v261210'), plan, 'v261210')))
  assert.equal(stats.lineups.length, 10)
  assert.deepEqual(stats.contrasts[0].present, [6586, 40.1, 75.5, 2.42])
  assert.deepEqual(stats.contrasts[0].absent, [5506, 18.9, 42, 3.75])
  assert.equal(stats.skipped[0].partner, '瑶')
})

test('补丁不符或页面仍显示上一组数据时拒绝快照', async () => {
  await assert.rejects(capture(fixture('old'), plan, 'v261210'), /版本/)
  await assert.rejects(capture(fixture('v261210', true), plan, 'v261210'), /超时/)
})
