// 在已打开本地 index.html 的浏览器页面中运行。无需联网或加载第三方库。
export function checkBoard() {
  const $ = (selector) => document.querySelector(selector);
  const all = (selector) => [...document.querySelectorAll(selector)];
  const check = (condition, message) => {
    if (!condition) throw new Error(message);
  };
  const { board, cards } = JSON.parse($('#data').textContent);
  const count = Object.keys(cards).length;
  if (!board) {
    check($('nav').hidden && $('#board').hidden && !$('#atlas').hidden, '无实战数据时应显示图鉴');
    $('#reset').click();
    check(all('#list button').length === count && $('#atlas h1').textContent, '图鉴未完整加载');
    return { cards: count, rows: 0 };
  }
  $('#show-board').click();
  $('#clear').click();
  let rows = 0;
  for (const tab of all('[data-goal]')) {
    tab.click();
    const goal = tab.dataset.goal;
    const buttons = all('.ranking-row');
    check(buttons.length === board.boards[goal].length, '榜单数量不一致');
    for (const [i, button] of buttons.entries()) {
      button.click();
      const index = board.boards[goal][i];
      const row = board.entries[index];
      const name = (id) => cards['heroCards:' + id].name;
      const title = [...row.core, row.partner].map(name).join(' ＋ ');
      check(Number(button.dataset.i) === index && $('#board h1').textContent === title, '榜单顺序或标题错误');
      const rate = (value) => value.toFixed(board.api ? 2 : 1) + '%';
      check($('.bars .present strong').textContent === rate(row.present[goal]) &&
        $('.bars .absent strong').textContent === rate(row.absent[goal]), '当前榜图形指标错误');
      check(!$('.exact').open && !$('.lineups').open && !$('.evidence').open &&
        !$('.peers')?.open, '详情默认展开');
      check($('.match-chart').checkVisibility() && !$('.exact table').checkVisibility(),
        '主图或明细表的初始可见性错误');
      $('.exact summary').click();
      const metric = $('.exact > table').tBodies[0].rows[0].cells;
      check(metric[1].textContent.replaceAll(',', '') === String(row.present.count) &&
        metric[2].textContent === rate(row.present.first) && metric[3].textContent === rate(row.present.top3) &&
        metric[4].textContent === row.present.rank.toFixed(2), '完整数据缺失');
      check(all('.card-facts details').length === row.core.length + 1, '卡面数量不匹配');
      check(Boolean($('.checked')) === (row.directions.length > 1), '换位对照缺失或错配');
      const choices = all('.targets button');
      check(choices.length === row.directions.length && choices.every((b) =>
        row.directions.some((r) => b.textContent.includes(name(r.partner)))), '换位按钮包含未查方向');
      for (const [j, t] of row.directions.entries()) {
        if (!t.checked_at) continue;
        const time = all('.checked tbody tr')[j].cells[0].querySelector('small').textContent;
        check(time === t.present_at.slice(11, 16) + ' 复查', '换位表未使用包含组查询时间');
      }
      if ($('.peers')) {
        $('.peers').open = true;
        check($('.peers button') && !$('.peers').textContent.includes('[object'), '搭档链接无法点击');
      }
      if (i === 0) {
        $('.evidence summary').click();
        $('.lineups summary').click();
        const section = $('.card-facts details');
        section.open = true;
        const member = $('.formation .member');
        check(member.checkVisibility() && section.checkVisibility(), '无法展开阵容或卡面');
        member.scrollIntoView({ block: 'center' });
        const top = window.scrollY;
        member.click();
        check(!$('#atlas').hidden && $('#atlas h1').textContent === name(row.core[0]), '图鉴标题错误');
        check(!$('#reverse').hidden && all('#list button').length === count, '图鉴反查入口或卡牌缺失');
        $('#show-board').click();
        check(!$('#board').hidden && $('#board h1').textContent === title, '图鉴修改了组合标题');
        check(section.open && Math.abs(window.scrollY - top) <= 1, '图鉴返回时丢失展开状态或阅读位置');
      }
      rows++;
    }
  }
  document.querySelector(board.boards.first.length ? '[data-goal=first]' : '[data-goal=top3]').click();
  window.scrollTo(0, 0);
  return { cards: count, rows };
}

// 枚举每个组合缺一张牌的情况。方向未查时，不能拿另一方向的正差值补位。
export function checkHands() {
  const $ = (selector) => document.querySelector(selector);
  const { board, cards } = JSON.parse($('#data').textContent);
  const name = (id) => cards['heroCards:' + id].name;
  const results = { original: 0, alternate: 0, unknown: 0 };
  if (!board) return results;
  $('#show-board').click();
  for (const [goal, ids] of Object.entries(board.boards)) {
    $('[data-goal="' + goal + '"]').click();
    for (const i of ids) {
      const row = board.entries[i], members = [...row.core, row.partner];
      for (const id of members) {
        const held = members.filter((n) => n !== id).reverse().map(name).join(' + ');
        $('#owned').value = held;
        $('#owned').dispatchEvent(new Event('input'));
        $('#ranking [data-i="' + i + '"]').click();
        if (document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)
          throw new Error(held + ' 横向列表撑宽了页面');
        const trial = id === row.partner ? row : row.directions.find((r) => r.partner === id);
        const table = $('.exact > table');
        if (!$('.hand-line b')?.textContent.includes(name(id))) throw new Error(held + ' 缺牌错误');
        if (!trial) {
          if (table || $('.match-chart,.save-card') || !$('.missing-trial') || $('.original').open)
            throw new Error(held + ' 误用其他方向');
          results.unknown++;
          continue;
        }
        const lines = table.tBodies[0].rows, metric = goal === 'first' ? 2 : 3;
        if (!$('.save-card')?.checkVisibility()) throw new Error(held + ' 缺分享图按钮');
        if (trial.checked_at && trial.present[goal] !== row.present[goal] &&
            !$('#ranking [aria-pressed=true] strong').textContent.includes('原榜'))
          throw new Error(held + ' 没有区分原榜和复查');
        const summary = $('#ranking [aria-pressed=true] .rank-name').textContent;
        if (Boolean(trial.checked_at) !== summary.includes('复查')) throw new Error(held + ' 来源标记错误');
        if (trial.checked_at && !$('.revision')?.textContent.includes(trial.present_at.slice(11, 16)))
          throw new Error(held + ' 复查时间错误');
        if (!trial.eligible.includes(goal) && !/未达|仅供核查/.test($('.match-chart').innerText))
          throw new Error(held + ' 门槛提示缺失');
        if (trial.imbalance && !$('.match-chart .warning')?.innerText.includes(trial.imbalance.toFixed(1)))
          throw new Error(held + ' 失衡隐藏');
        if (Math.min(trial.present.count, trial.absent.count) < board.min_sample &&
            !$('.match-chart.limited')?.innerText.includes('样本不足')) throw new Error(held + ' 样本不足未优先提示');
        const delta = trial.delta[goal], headline = $('.outcome').innerText;
        if (!headline.includes('有' + name(id) + '时') || !headline.includes(delta > 0 ? '高' : delta < 0 ? '低' : '持平') ||
            (delta && (!headline.includes(Math.abs(delta).toFixed(board.api ? 2 : 1)) || !headline.includes('个百分点'))))
          throw new Error(held + ' 首屏差值或单位错误');
        for (const [j, group] of [trial.present, trial.absent].entries()) {
          const bar = j ? $('.bar-line.absent') : $('.bar-line.present');
          const track = bar.querySelector('.track');
          if (bar.querySelector('.group-label').textContent !== (j ? '无' : '有') + name(id) ||
              bar.querySelector('strong').textContent !== group[goal].toFixed(board.api ? 2 : 1) + '%' ||
              bar.querySelector('small').textContent.replaceAll(',', '') !== group.count + ' 条' ||
              track.clientWidth < 55 || Math.abs(track.firstChild.clientWidth - track.clientWidth * group[goal] / 100) > 1)
            throw new Error(held + ' 图表与数据不符');
          if (!lines[j].cells[0].textContent.includes(name(id)) ||
              lines[j].cells[1].textContent.replaceAll(',', '') !== String(group.count) ||
              lines[j].cells[metric].textContent !== group[goal].toFixed(board.api ? 2 : 1) + '%')
            throw new Error(held + ' 对照样本或目标错配');
        }
        if (Number(lines[2].cells[metric].textContent) !== trial.delta[goal]) throw new Error(held + ' 差值错误');
        results[id === row.partner ? 'original' : 'alternate']++;
      }
    }
  }
  $('#clear').click();
  $(board.boards.first.length ? '[data-goal=first]' : '[data-goal=top3]').click();
  window.scrollTo(0, 0);
  return results;
}

// 2026-12-13 完整快照的边界场景。未入榜对照和未查方向都不能当作补牌建议。
export function checkExamples() {
  const $ = (s) => document.querySelector(s);
  const all = (s) => [...document.querySelectorAll(s)];
  const check = (ok, label) => { if (!ok) throw new Error(label); };
  const search = (q) => {
    $('#owned').value = q;
    $('#owned').dispatchEvent(new Event('input'));
  };
  $('#show-board').click();
  $('#clear').click();
  $('[data-goal=first]').click();
  const initial = $('.outcome').textContent;
  $('#owned').value = 'diaochan';
  $('#owned').dispatchEvent(new InputEvent('input', { isComposing: true }));
  check($('.outcome')?.textContent === initial, '中文输入尚未确认时页面闪动');
  check($('.thirds button').textContent.includes('蔡文姬'), '首张卡缺少第三位入口');
  $('.thirds button').click();
  check($('.outcome').textContent.includes('低5.34'), '第三位问题未切换到对应对照');
  $('#clear').click();
  search('蝉 吕布');
  check(!$('#resolve-name').hidden && !$('.match-chart'), '没有先消除简称歧义');
  all('#resolve-name button').find((b) => b.textContent === '貂蝉').click();
  check($('#owned').value === '貂蝉 吕布' && $('#resolve-name').hidden, '补全名字后丢失其他手牌');
  $('.thirds button').click();
  check($('.exact > table').textContent.includes('-5.34') && $('.outcome').textContent.includes('低5.34'),
    '已有吕布时搭档错位');
  const swap = (label) => all('.targets button').find((b) => b.textContent.includes(label)).click();
  swap('吕布');
  check($('.outcome').textContent.includes('高21.34') && $('#owned').value === '貂蝉 ＋ 蔡文姬' &&
    document.activeElement === $('.targets [aria-pressed=true]'), '换位没有同步手牌、差值和键盘焦点');
  swap('蔡文姬');
  check($('.outcome').textContent.includes('低5.34') && $('#owned').value === '貂蝉 ＋ 吕布', '换位后未恢复原方向');
  $('.play-tip button').click();
  check($('.evidence').open && all('.card-facts details[open]').length === 2, '卡面条件未同时展开双方原文');
  search('貂蝉 曹操');
  check($('.missing-trial').textContent.includes('蔡文姬') && !$('.original').open &&
    !$('.empty > table') && $('.original table').textContent.includes('-11.51'), '未入榜方向错配');
  search('貂蝉 蔡文姬 曹操');
  check($('.empty > table').textContent.includes('-19.05'), '未入榜数据丢失');
  search('周瑜 瑶');
  check(!$('.empty table') && $('.empty').textContent.includes('尚未'), '缺数据误报为负向');
  search('李信 铠');
  check(all('.original').some((e) => e.textContent.includes('仅入稳定榜') &&
    e.textContent.includes('+0.61') && e.textContent.includes('+8.69')), '两人组跨榜结果丢失');
  search('吕布');
  all('.ranking-row').find((b) => b.textContent.includes('蔡文姬')).click();
  check(!$('.match-chart') && !$('.original').open && $('.missing-trial').textContent.includes('先补谁'),
    '还缺两位时不应直接显示有无已有英雄的对照');
  $('.contrast .options button').click();
  check($('#board h1').textContent === '貂蝉 ＋ 吕布' && $('#owned').value === '吕布', '双卡入口丢失已有英雄');
  search('铠 盾山');
  check($('.extra-review')?.open && $('.extra-review table').textContent.includes('+10.61') &&
    !$('.ranking-row'), '换位复查被原榜筛掉或影响排名');
  search('公孙离 钟馗');
  check($('.ranking-row') && $('.extra-review summary')?.textContent.includes('+7.45'),
    '有原榜结果时丢失其他达标复查');
  $('[data-goal=top3]').click();
  search('甄姬');
  check($('.extra-review')?.open && $('.extra-review table').textContent.includes('+14.79'), '稳定榜复查缺失');
  search('公孙离 虞姬');
  $('[data-goal=top3]').click();
  const pair = all('.ranking-row').find((b) => b.querySelector('.name-list').textContent === '公孙离 ＋ 虞姬');
  pair.click();
  const yao = (b) => b.textContent.includes('瑶') && b.textContent.includes('11.4');
  check(all('.ranking-row').some(yao) && all('.contrast .options button').some(yao), '差值未提示失衡');
  all('.contrast .options button').find(yao).click();
  check($('.peers table').textContent.includes('8,082') && $('.peers table').textContent.includes('709') &&
    $('.peers table').textContent.includes('11.4'), '同核心样本风险缺失');
  $('#clear').click();
  $('[data-goal=first]').click();
  window.scrollTo(0, 0);
  return true;
}

// 在完整快照的登顶榜首页运行。浏览器把文件保存在本轮的临时目录。
export async function checkShareExport(page) {
  const download = page.waitForEvent('download');
  await page.click('.save-card', { label: '核对本地分享图' });
  const file = await download;
  const { readFile } = await import('node:fs/promises');
  const bytes = await readFile(await file.path());
  if (!file.suggestedFilename().includes('貂蝉-有无吕布-登顶率') ||
      bytes.toString('hex', 0, 8) !== '89504e470d0a1a0a' ||
      bytes.readUInt32BE(16) !== 1080 || bytes.readUInt32BE(20) !== 1350)
    throw new Error('分享图格式、尺寸或方向错误');
  return true;
}
