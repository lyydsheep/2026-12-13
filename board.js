const heroKey = (id) => 'heroCards:' + id;
const hero = (id) => cards[heroKey(id)];
const names = (members) => members.map((id) => hero(id).name).join(' ＋ ');
const members = (row) => [...row.core, row.partner];
const formatCount = (n) => n.toLocaleString('zh-CN');
const rate = (n) => n.toFixed(board.api ? 2 : 1) + '%';
const gap = (n) => (n > 0 ? '+' : '') + n.toFixed(board.api ? 2 : 1);
const labels = { first: '登顶率', top3: '前三率' };
const boardNames = { first: '登顶榜', top3: '稳定榜' };
const heroIds = Object.keys(cards).filter((key) => key.startsWith('heroCards:')).map((key) => Number(key.split(':')[1]));
const sameGroup = (a, b) => a.length === b.length && a.every((id) => b.includes(id));
const tested = [...Object.values(board.entries), ...board.other];
let goal = board.boards.first.length ? 'first' : 'top3';
let activeRow;
let hand = readHand('');
let readingPosition = 0;

function readHand(input) {
  const terms = [...new Set(input.trim().split(/[\s+,，、＋]+/u).filter(Boolean))];
  const matches = terms.map((word) => {
    const exact = heroIds.find((id) => hero(id).name === word);
    return exact != null ? [exact] : heroIds.filter((id) => hero(id).name.includes(word));
  });
  const known = [...new Set(matches.filter((ids) => ids.length === 1).flat())];
  const ambiguous = matches.findIndex((ids) => ids.length > 1);
  return {
    terms, known, complete: matches.every((ids) => ids.length === 1),
    ambiguous, options: matches[ambiguous],
    includes: (row) => matches.every((options) => options.some((id) => members(row).includes(id))),
  };
}

function forHand(row, query) {
  if (!query.complete || !query.known.length) return { trial: row, missing: [] };
  const missing = members(row).filter((id) => !query.known.includes(id));
  if (missing.length !== 1 || missing[0] === row.partner) return { trial: row, missing };
  // 只有固定已有英雄的对照才能回答缺牌问题。缺失时保留未知状态。
  const trial = row.directions?.find((r) => r.partner === missing[0] && sameGroup(r.core, query.known));
  return { trial, missing };
}

function action(label, css, run) {
  const b = el('button', label, css);
  b.onclick = run;
  return b;
}

function resolveName() {
  const box = $('#resolve-name');
  const { terms, ambiguous, options } = hand;
  box.replaceChildren();
  box.hidden = !options;
  if (!options) return;
  box.append(el('p', '“' + terms[ambiguous] + '”匹配 ' + options.length + ' 位，请' +
    (options.length > 6 ? '输入全名' : '选一位')));
  if (options.length > 6) return;
  const choices = el('div', null, 'options');
  for (const id of options) choices.append(action(hero(id).name, 'gold', () => {
    $('#owned').value = terms.map((term, i) => i === ambiguous ? hero(id).name : term).join(' ');
    refresh(goal, true);
    $('#owned').focus({ preventScroll: true });
  }));
  box.append(choices);
}

function showAtlas(id) {
  if (!$('#board').hidden) readingPosition = window.scrollY;
  $('#board').hidden = true;
  $('#atlas').hidden = false;
  $('#show-board').setAttribute('aria-pressed', false);
  $('#show-atlas').setAttribute('aria-pressed', true);
  if (id || !$('#list').children.length) {
    resetFilters();
    choose(id || start);
    reveal();
  }
  window.scrollTo(0, 0);
}

function showBoard(resume = true) {
  $('#board').hidden = false;
  $('#atlas').hidden = true;
  $('#show-board').setAttribute('aria-pressed', true);
  $('#show-atlas').setAttribute('aria-pressed', false);
  keepRankVisible();
  window.scrollTo(0, resume ? readingPosition : 0);
}

function updateReverse(id) {
  const button = $('#reverse');
  const hasCard = (i) => members(board.entries[i]).some((n) => heroKey(n) === id);
  const target = board.boards[goal].some(hasCard) ? goal : ['first', 'top3'].find((key) => board.boards[key].some(hasCard));
  button.hidden = !target;
  button.textContent = '查看' + cards[id].name + '的实战组合 →';
  button.onclick = () => {
    $('#owned').value = cards[id].name;
    showBoard(false);
    refresh(target);
    $('#owned').focus({ preventScroll: true });
  };
}

function portraitButton(id, selected) {
  const card = hero(id);
  const b = action(null, selected ? 'member chosen' : 'member', () => showAtlas(heroKey(id)));
  b.append(portrait(card), el('span', card.name));
  b.setAttribute('aria-label', '在图鉴中查看' + card.name);
  return b;
}

function nameList(row) {
  const title = el('span', null, 'name-list');
  members(row).forEach((id, i) => {
    const unit = el('span');
    if (i) unit.append(el('span', ' ＋ ', 'plus'));
    unit.append(hero(id).name);
    title.append(unit);
  });
  return title;
}

function spotlight(entry, pos, choice, ready) {
  const panel = el('div', null, 'spotlight');
  const { missing, trial } = choice;
  const partner = hero(missing.length === 1 ? missing[0] : entry.partner);
  if (partner.image) {
    const img = el('img');
    img.src = partner.image;
    img.alt = '';
    panel.append(img);
  } else panel.append(portrait(partner));
  const { date, days } = board.scope;
  const title = el('h1');
  title.tabIndex = -1;
  title.append(nameList(entry));
  const rank = boardNames[goal] + ' ' + String(pos).padStart(2, '0');
  const facts = ready ? chartFacts(trial) : null;
  const kicker = el('div', null, 'kicker');
  kicker.append(el('b', rank), [date, '近' + days + '天'].join(' · '));
  panel.append(kicker, title);
  const line = el('p', null, 'hand-line');
  if (hand.known.length && hand.complete) {
    if (missing.length) line.append('已有 ' + names(hand.known));
    line.append(el('b', missing.length ? '还缺 ' + names(missing) : '已集齐', 'gold'));
  }
  if (ready && !missing.length) line.append('固定 ' + names(trial.core));
  if (facts?.time) line.append(el('span', facts.time, 'revision'));
  if (line.hasChildNodes()) panel.append(line);
  if (facts) {
    const scope = el('div', null, 'scope');
    const save = action('保存分享图 ↓', 'save-card', () => {
      try {
        const link = el('a');
        link.download = '弈研录-' + names(trial.core) + '-有无' + facts.partner + '-' + facts.metric + '.png';
        link.href = shareImage(facts);
        link.click();
      } catch {
        save.textContent = '未能生成，请重试';
      }
    });
    scope.append(el('span', facts.context + ' · ' + facts.limit), save);
    panel.append(matchChart(facts), scope);
  }
  return panel;
}

function chartFacts(row) {
  const partner = hero(row.partner).name;
  const diff = row.delta[goal];
  const minimum = Math.min(row.present.count, row.absent.count);
  const small = minimum < board.min_sample;
  const warnings = [];
  if (small) warnings.push('较小组仅 ' + minimum + ' 条，未满 ' + board.min_sample + ' 条');
  if (row.count_gap) warnings.push('总数相差 ' + Math.abs(row.count_gap) + ' 条');
  if (row.imbalance) warnings.push('样本失衡 ' + row.imbalance.toFixed(1) + ' 倍');
  if (!small && !row.eligible.includes(goal)) warnings.push('这项对照未达' + boardNames[goal] + '门槛');
  const groups = ['present', 'absent'].map((key) => ({
    key, label: (key === 'present' ? '有' : '无') + partner,
    percent: row[key][goal], count: formatCount(row[key].count) + ' 条',
  }));
  return {
    partner, core: names(row.core), groups, metric: labels[goal], diff,
    direction: diff > 0 ? '高' : diff < 0 ? '低' : '持平',
    amount: Math.abs(diff).toFixed(board.api ? 2 : 1),
    alert: small ? '样本不足' : row.count_gap ? '样本总数不符' : '',
    warning: warnings.join(' · '),
    context: board.api ? '分段未确认' : board.scope.mode + ' · ' + board.scope.segment,
    limit: '终局差异不能预测换牌收益',
    time: row.checked_at ? '复查 ' + row.present_at.slice(11, 16) : '',
  };
}

function matchChart({ partner, groups, metric, diff, direction, amount, alert, warning }) {
  const chart = el('div', null, 'match-chart');
  if (alert) {
    chart.classList.add('limited');
    chart.append(el('strong', alert + '，仅供核查', 'risk'));
  }
  const headline = el('h2', null, 'outcome');
  const value = el('strong', direction, alert || !diff ? '' : diff > 0 ? 'positive' : 'negative');
  if (diff) value.append(el('b', amount));
  const difference = el('span');
  difference.append(value);
  if (diff) difference.append('个百分点');
  headline.append(el('span', '有' + partner + '时，' + metric), difference);
  chart.append(headline);
  const bars = el('div', null, 'bars');
  for (const { key, label, percent, count } of groups) {
    const track = el('span', null, 'track');
    track.setAttribute('aria-hidden', 'true');
    const fill = el('span');
    fill.style.width = percent + '%';
    track.append(fill);
    const line = el('div', null, 'bar-line ' + key);
    line.append(el('span', label, 'group-label'), track, el('strong', rate(percent)), el('small', count));
    bars.append(line);
  }
  chart.append(bars);
  if (warning) chart.append(el('p', warning, 'warning'));
  return chart;
}

// 分享图只绘制本次对照的文字和图形，不把卡牌美术或页面控件带出去。
function shareImage(facts) {
  const { partner, core, groups, metric, diff, direction, amount, alert, warning, context, limit, time } = facts;
  const { date, days } = board.scope;
  const canvas = el('canvas');
  canvas.width = 1080;
  canvas.height = 1350;
  const ctx = canvas.getContext('2d');
  ctx.scale(3, 3);
  const gold = '#f3d098', white = '#faf6ed', soft = '#c2beda';
  const accent = alert || !diff ? gold : diff > 0 ? '#94e4cd' : '#ffb2a0';
  function print(text, x, y, size, color, weight = 500, width = 312, right = false) {
    ctx.fillStyle = color;
    ctx.textAlign = right ? 'right' : 'left';
    ctx.font = weight + ' ' + size + 'px system-ui, "PingFang SC", sans-serif';
    ctx.fillText(text, x, y, width);
    return Math.min(width, ctx.measureText(text).width);
  }
  const bg = ctx.createLinearGradient(30, 0, 330, 450);
  bg.addColorStop(0, '#2c2942');
  bg.addColorStop(1, '#10101c');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, 360, 450);
  ctx.lineWidth = .7;
  for (const radius of [102, 128, 133, 162]) {
    ctx.beginPath();
    ctx.arc(351, 12, radius, 0, Math.PI * 2);
    ctx.strokeStyle = gold + '2e';
    ctx.stroke();
  }
  ctx.save();
  ctx.translate(34, 31);
  ctx.rotate(Math.PI / 4);
  ctx.strokeStyle = gold;
  ctx.strokeRect(-7, -7, 14, 14);
  ctx.fillStyle = gold;
  ctx.fillRect(-4, -4, 8, 8);
  ctx.restore();
  print('弈研录  /  王者万象棋', 51, 36, 13, gold, 650);
  print(date + ' · 近' + days + '天', 336, 36, 11, soft, 500, 139, true);
  print('固定 ' + core, 24, 81, 15, soft);
  print('有' + partner + '时，' + metric + '差多少？', 24, 114, partner.length > 5 ? 19 : 23, white, 700);
  if (alert) {
    print(alert, 24, 161, 30, gold, 750);
    print('仅供核查 · ' + direction + (diff ? ' ' + amount + ' 个百分点' : ''), 25, 183, 13, soft);
  } else if (diff) {
    print(direction, 24, 177, 26, accent, 650);
    const width = print(amount, 58, 179, 55, accent, 750, 177);
    print('个百分点', 67 + width, 177, 16, white);
  } else print('两组持平', 24, 175, 36, accent, 700);
  groups.forEach(({ label, percent, count }, i) => {
    const y = 229 + 63 * i, color = i ? soft : gold;
    const width = print(label, 24, y, 16, white, 650, 139);
    print(count, 34 + width, y, 12, soft, 500, 65);
    print(rate(percent), 336, y, 21, color, 700, 92, true);
    ctx.fillStyle = '#ffffff1a';
    ctx.fillRect(24, y + 11, 312, 9);
    ctx.fillStyle = color;
    ctx.fillRect(24, y + 11, 312 * percent / 100, 9);
  });
  print(warning || '两组都包含' + core + '。', 24, 349, 13, warning ? gold : soft, 550);
  print(limit + '。', 24, 371, 13, white);
  ctx.fillStyle = '#ffffff28';
  ctx.fillRect(24, 392, 312, 1);
  print(['万象棋大数据', version, context, time].filter(Boolean).join(' · '), 24, 421, 11, soft);
  return canvas.toDataURL('image/png');
}

function fold(css, title, hint) {
  const box = el('details', null, css);
  const summary = el('summary', title);
  if (hint) summary.append(el('small', hint));
  box.append(summary);
  return box;
}

function table(title, headers, rows) {
  const table = el('table');
  table.setAttribute('aria-label', title);
  const header = table.createTHead().insertRow();
  for (const text of headers) {
    const th = el('th', text);
    th.scope = 'col';
    header.append(th);
  }
  const body = table.createTBody();
  for (const [name, ...values] of rows) {
    const tr = body.insertRow(), th = el('th');
    th.scope = 'row';
    th.append(name);
    tr.append(th);
    for (const value of values) tr.insertCell().append(value);
  }
  return table;
}

function signed(value, isRank = false) {
  const good = isRank ? value < 0 : value > 0;
  const text = isRank ? (value > 0 ? '+' : '') + value.toFixed(2) : gap(value);
  return el('strong', text, value === 0 ? '' : good ? 'positive' : 'negative');
}

function comparedRate(group) {
  const cell = el('span', rate(group[goal]));
  cell.append(el('small', formatCount(group.count) + ' 条'));
  return cell;
}

function riskText(row) {
  if (!row) return '';
  if (row.count_gap) return '总数不符';
  if (Math.min(row.present.count, row.absent.count) < board.min_sample) return '样本不足';
  return row.imbalance ? '失衡 ' + row.imbalance.toFixed(1) + ' 倍' : '';
}

function handDelta(trial) {
  if (!trial) return '缺少对照';
  return (trial.checked_at ? '复查 ' : '') + gap(trial.delta[goal]) + ' 个百分点';
}

function selectHand(index, held) {
  $('#owned').value = names(held);
  activeRow = index;
  refresh(goal, true);
  $('.spotlight h1').focus({ preventScroll: true });
  const rect = $('.spotlight').getBoundingClientRect();
  if (rect.top < 0 || rect.bottom > innerHeight) $('#combination').scrollIntoView({ block: 'start' });
}

function showExtraReviews(panel, expand = false) {
  if (!hand.complete || !hand.known.length) return;
  const other = goal === 'first' ? 'top3' : 'first';
  for (const i of board.boards[other]) {
    const entry = board.entries[i];
    if (board.boards[goal].some((id) => sameGroup(members(board.entries[id]), members(entry)))) continue;
    const r = entry.directions.find((v) => v.checked_at && sameGroup(v.core, hand.known) && v.eligible.includes(goal));
    if (!r) continue;
    const extra = el('details', null, 'extra-review');
    extra.open = expand;
    const title = ['另有复查达标', '缺' + hero(r.partner).name, labels[goal] + '差 ' + gap(r.delta[goal]) +
      ' 个百分点', riskText(r)].filter(Boolean).join(' · ');
    extra.append(el('summary', title), el('p', '固定' + names(r.core) + '，比较有无' + hero(r.partner).name +
      '。方向达到' + boardNames[goal] + '门槛，复查不参与原榜排名。', 'caption'), contrastTable(r),
      el('p', '北京时间，包含组 ' + r.present_at.slice(11, 19) + '，排除组 ' + r.absent_at.slice(11, 19) +
        '。终局差值不能当作换牌收益。', 'muted'));
    sampleWarnings(extra, r);
    panel.append(extra);
  }
}

function comparePartners(row) {
  const choices = tested.filter((r) => sameGroup(r.core, row.core));
  for (const entry of Object.values(board.entries)) {
    const alt = entry.directions.find((r) => sameGroup(r.core, row.core));
    if (alt && !choices.some((r) => r.partner === alt.partner)) choices.push(alt);
  }
  if (choices.length < 2) return null;
  choices.sort((a, b) => b.delta[goal] - a.delta[goal]);
  const eligible = choices.filter((r) => r.eligible.includes(goal));
  const best = eligible.reduce((a, b) => a && a.present[goal] >= b.present[goal] ? a : b, null);
  const title = '固定' + names(row.core) + '，比较 ' + choices.length + ' 位搭档';
  const box = fold('peers', '比较搭档', '固定' + names(row.core) + ' · ' + choices.length + ' 位');
  const extra = el('div', null, 'peer-detail');
  extra.hidden = true;
  const rows = choices.map((r) => {
    const name = hero(r.partner).name;
    const id = board.boards[goal].find((i) => sameGroup(members(board.entries[i]), members(r)));
    const current = r.partner === row.partner;
    const who = el('span');
    if (current) who.append(el('b', name + ' · 当前', 'gold'));
    else if (id != null) who.append(action(name + ' ↗', 'gold', () => {
      selectHand(id, r.core);
      $('.peers').open = true;
    }));
    else {
      const more = action(name + ' ↓', 'gold', () => {
        const open = more.getAttribute('aria-expanded') !== 'true';
        for (const b of box.querySelectorAll('[aria-expanded]')) b.setAttribute('aria-expanded', false);
        more.setAttribute('aria-expanded', open);
        extra.hidden = !open;
        extra.replaceChildren();
        if (open) {
          appendUnranked(extra, r);
          extra.scrollIntoView({ block: 'nearest' });
        }
      });
      more.setAttribute('aria-expanded', false);
      who.append(more);
    }
    if (r.checked_at) who.append(el('small', '换位复查'));
    if (!r.eligible.includes(goal)) who.append(el('small', id == null ? '未入本榜' : '此方向未达标'));
    const diff = el('span');
    diff.append(signed(r.delta[goal]));
    if (r.imbalance) diff.append(el('small', '失衡 ' + r.imbalance.toFixed(1) + '倍', 'risk'));
    if (r.count_gap) diff.append(el('small', '总数不符', 'risk'));
    if (Math.min(r.present.count, r.absent.count) < board.min_sample) diff.append(el('small', '样本不足', 'risk'));
    return [who, comparedRate(r.present), comparedRate(r.absent), diff];
  });
  const t = table(title, ['搭档', '包含组', '排除组', '差值'], rows);
  t.tBodies[0].rows[choices.findIndex((r) => r.partner === row.partner)].className = 'current';
  box.append(el('p', best ? '达标方向中，' + hero(best.partner).name + '同场' + labels[goal] + '最高（' +
    rate(best.present[goal]) + '），' + hero(eligible[0].partner).name + '的差值最大（' +
    gap(eligible[0].delta[goal]) + ' 个百分点）。' : '这些方向都未达本榜门槛。', 'caption'),
    el('p', '按' + labels[goal] + '差值排序，含未入榜方向。样本可能重叠。', 'muted'), t, extra);
  return box;
}

function contrastTable(row) {
  const name = hero(row.partner).name, d = row.delta;
  const metrics = (s) => [formatCount(s.count), rate(s.first), rate(s.top3), s.rank.toFixed(2)];
  return table('固定' + names(row.core) + '后的搭档对照', ['终局条件', '样本数', '登顶率', '前三率', '平均名次'], [
    ['包含' + name, ...metrics(row.present)],
    ['排除' + name, ...metrics(row.absent)],
    ['差值', '—', signed(d.first), signed(d.top3), signed(d.rank, true)],
  ]);
}

function sampleWarnings(panel, row) {
  if (row.count_gap)
    panel.append(el('p', '分组样本之和与核心查询相差 ' + Math.abs(row.count_gap) + ' 条，窗口可能不同。', 'warning'));
  if (row.imbalance)
    panel.append(el('p', '样本量不均衡。较大组是较小组的 ' + row.imbalance.toFixed(1) + ' 倍，较小组更容易受个别结果影响。', 'warning'));
  if (Math.min(row.present.count, row.absent.count) < board.min_sample)
    panel.append(el('p', '至少一组不足 ' + board.min_sample + ' 条，样本不足。', 'warning'));
}

function compareDirections(entry) {
  const checked = el('div', null, 'checked');
  checked.append(el('h3', '固定其余英雄，逐一比较'));
  const rows = entry.directions.map((r) => {
    const name = el('span', hero(r.partner).name);
    name.append(el('small', r.checked_at ? r.present_at.slice(11, 16) + ' 复查' : '原始对照'));
    if (riskText(r)) name.append(el('small', riskText(r), 'risk'));
    const counts = el('span', formatCount(r.present.count));
    counts.append(el('small', formatCount(r.absent.count)));
    return [name, counts, signed(r.delta.first), signed(r.delta.top3), signed(r.delta.rank, true)];
  });
  checked.append(table('轮流排除不同成员', ['对比有无', '有 / 无样本', '登顶率差', '前三率差', '名次差'], rows));
  const note = entry.directions.some((r) => r.checked_at)
    ? '样本数上行为有、下行为无。复查时间取包含组查询时刻（北京时间）。窗口重叠，样本不能相加或视为独立复验。'
    : '样本数上行为有、下行为无。各组样本可能重叠。';
  checked.append(el('p', note, 'muted'));
  return checked;
}

function ruleSummary(clue) {
  const a = cards[clue.a].name, b = cards[clue.b].name;
  if (clue.relation === 'responds' && clue.topic === '牺牲') {
    const skill = clue.note.match(/友军触发牺牲时，([^）。]+)/);
    if (skill) return a + '触发牺牲时，' + skill[1] + '。';
  }
  switch (clue.topic) {
    case '三分登场 · 三分续航': {
      const targets = clue.note.match(/吸血覆盖等级最高的 [0-9]+ 名三分英雄，觉醒后覆盖 [0-9]+ 名。/);
      if (targets) return b + '的' + targets[0];
      break;
    }
    case '三分用牌 · 三分续航':
      return a + '给低等级三分队友加级，' + b + '的吸血优先给高等级三分队友。';
    case '觉醒攻速 · 觉醒加级':
      return '场上觉醒的人越多，' + a + '攻速越高。主力先觉醒才能吃到' + b + '的加级。';
    case '邻位赋予牺牲 · 阵亡成长':
      return a + '给左右邻位赋予牺牲。他们阵亡后能否触发' + b + '的成长待验证。';
    case '三分登场 · 阵营目标':
      return a + '登场时，已在场的' + b + '也能加级。';
    case '获得古币 · 古币转级':
      return '古币要给' + b + '用，才能给装备最多的另一位英雄加级。';
    case '召唤图腾 · 图腾成长':
      return a + '的图腾要在场，才能计入' + b + '的开团加级。';
  }
  return clue.note;
}

function mechanismTip(entry, target) {
  const clues = entry.links.map((i) => edges[i]).filter((e) => [e.a, e.b].includes(heroKey(target)));
  const clue = clues.find((e) => e.relation === 'responds') || clues[0];
  const card = hero(target);
  const line = el('div', null, 'play-tip');
  let label = '卡面提示', text;
  if (clue) text = ruleSummary(clue);
  else {
    const skill = card.rows.find((r) => r.role === '战斗技能' && /最近(的友方英雄|友军)/.test(r.text));
    const positioning = skill?.text.split(/[。\n]/).find((s) => /最近(的友方英雄|友军)/.test(s));
    label = '仅见同场';
    const base = card.rows.find((r) => r.role === '基础')?.text.split('\n').at(-1);
    text = positioning ? positioning.replace(/^(被动|主动)：/, '') + '。'
      : base && base.length <= 40 ? card.name + ' · ' + base : '未找到' + card.name + '与其他成员的直接联动。';
  }
  line.append(el('b', label), el('span', text));
  line.append(action('看原文', 'gold', () => {
    $('.evidence').open = true;
    const facts = document.querySelectorAll('.card-facts details');
    const keys = clue ? [clue.a, clue.b] : [heroKey(target)];
    const indices = members(entry).map(heroKey).flatMap((key, i) => keys.includes(key) ? [i] : []);
    for (const i of indices) facts[i].open = true;
    const targetCard = facts[indices[0]];
    targetCard.querySelector('summary').focus({ preventScroll: true });
    targetCard.scrollIntoView({ block: 'start' });
  }));
  return line;
}

function fullStats(entry, row, ready) {
  const partner = hero(row.partner).name;
  const box = fold(ready ? 'exact' : 'original', ready ? '完整数据' : '查看原榜对照', ready ? '登顶率 · 前三率 · 名次' : '有无' + partner);
  box.append(el('p', '固定' + names(row.core) + '，比较终局有无' + partner + '。', 'caption'));
  if (row.checked_at) {
    box.append(el('p', '本表取自 ' + row.present_at.slice(11, 16) + ' 的换位复查。近 ' + board.scope.days +
      ' 天窗口已滚动。原榜同场样本 ' + formatCount(entry.present.count) + ' 条，' +
      labels[goal] + ' ' + rate(entry.present[goal]) + '。', 'muted'));
  }
  const refreshed = entry.directions.find((r) => r.checked_at && r.partner === row.partner);
  if (row === entry && refreshed && (refreshed.present.count !== row.present.count || refreshed.delta[goal] !== row.delta[goal]))
    box.append(el('p', '本表为入榜数据。' + refreshed.present_at.slice(11, 16) +
      ' 复查的' + labels[goal] + '差为 ' + gap(refreshed.delta[goal]) + ' 个百分点。', 'muted'));
  box.append(contrastTable(row), el('p', '差值为有减无。比率差按百分点计，名次差为负表示更靠前。', 'muted'));
  sampleWarnings(box, row);
  if (row.partner_level != null)
    box.append(el('p', '初筛时' + partner + '终局平均 ' + row.partner_level.toFixed(1) + ' 级，不能据此判断启动门槛。', 'caption'));
  if (board.api) {
    const times = row.present_at && row.absent_at
      ? (row.from_screen ? '核心查询搭档行' : '直接查询包含组') + ' ' + row.present_at.slice(11, 19) +
        ' · 排除组 ' + row.absent_at.slice(11, 19) + '（北京时间）'
      : '历史快照未提供完整查询时间。';
    box.append(el('p', times, 'muted'));
  }
  if (entry.directions.length) box.append(compareDirections(entry));
  return box;
}

function changeTarget(entry, row) {
  const list = el('div', null, 'targets');
  list.setAttribute('role', 'group');
  list.setAttribute('aria-label', '选择要比较有无的英雄，自动固定其余人');
  list.append(el('span', '对比有无', 'muted'));
  for (const id of members(entry)) {
    if (id !== entry.partner && !entry.directions.some((r) => r.partner === id)) continue;
    const current = id === row.partner;
    const b = action(null, '', () => {
      if (current) return;
      selectHand(activeRow, members(entry).filter((n) => n !== id));
      $('.targets [aria-pressed=true]').focus({ preventScroll: true });
    });
    b.setAttribute('aria-pressed', current);
    b.append(portrait(hero(id)), hero(id).name);
    list.append(b);
  }
  return list;
}

function thirdChoices(entry) {
  const pair = members(entry);
  const options = el('div', null, 'options thirds');
  const ids = board.boards[goal].filter((i) => {
    const extension = board.entries[i];
    return extension.core.length === 2 && pair.every((id) => members(extension).includes(id));
  });
  if (!ids.length) return null;
  const preview = !hand.terms.length && ids.length === 1;
  if (!preview) options.append(el('span', '再看第三位 · ' + labels[goal] + '差', 'muted'));
  for (const i of ids) {
    const { trial, missing } = forHand(board.entries[i], { complete: true, known: pair });
    const b = action(null, '', () => selectHand(i, pair));
    const risk = riskText(trial);
    b.append(portrait(hero(missing[0])), names(missing) + (preview ? '也在场呢？' : ''));
    if (trial && !preview) b.append(el('span', handDelta(trial), trial.delta[goal] < 0 ? 'negative' : ''));
    if (risk || !trial) b.append(el('span', risk || '缺少对照', 'risk'));
    b.append(el('span', preview ? '看对照 →' : '↗', 'gold'));
    options.append(b);
  }
  return options;
}

function comparison(entry, choice, pos) {
  const panel = el('section', null, 'block contrast');
  const row = choice.trial || entry;
  const ready = Boolean(choice.trial && !hand.options && choice.missing.length <= 1);
  panel.append(spotlight(entry, pos, choice, ready));
  const actions = el('div', null, 'explore');
  if (ready) {
    if (entry.directions.length) actions.append(changeTarget(entry, row));
    actions.append(mechanismTip(entry, row.partner));
    if (entry.core.length === 1) {
      const more = thirdChoices(entry);
      if (more) actions.append(more);
    }
  } else if (hand.options) {
    actions.append(el('p', '请先确认英雄全名，再看缺牌对照。', 'missing-trial'));
  } else if (choice.missing.length > 1) {
    actions.append(el('p', '还缺两位，这组数据无法判断先补谁。', 'missing-trial'));
    const options = el('div', null, 'options');
    for (const missing of choice.missing) {
      const pair = [...hand.known, missing];
      const matches = (i) => sameGroup(members(board.entries[i]), pair);
      const tab = [goal, goal === 'first' ? 'top3' : 'first'].find((k) => board.boards[k].some(matches));
      if (!tab) continue;
      options.append(action('先看' + names(pair) + (tab === goal ? '' : ' · ' + boardNames[tab]) + ' ↗', 'gold', () => {
        activeRow = board.boards[tab].find(matches);
        refresh(tab, true);
        $('.spotlight h1').focus({ preventScroll: true });
      }));
    }
    if (options.childElementCount) actions.append(options);
  } else {
    actions.append(missingDirection(choice.missing[0]), mechanismTip(entry, choice.missing[0]));
  }
  panel.append(actions);
  showExtraReviews(panel);
  const details = fullStats(entry, row, ready);
  const peers = comparePartners(row);
  if (peers) (ready ? panel : details).append(peers);
  panel.append(details, compositions(entry), evidence(entry));
  return panel;
}

function pairText(e) {
  return cards[e.a].name + (e.directed ? ' → ' : ' ＋ ') + cards[e.b].name;
}

function evidence(row) {
  const covers = { full: '全员有线索', partial: '部分有线索', none: '仅见同场' };
  const panel = fold('evidence', '联动与卡面', covers[row.coverage]);
  const covered = new Set();
  for (const i of row.links) {
    const e = edges[i];
    covered.add(e.a);
    covered.add(e.b);
    const item = el('div', null, 'clue');
    const open = action(pairText(e) + ' ↗', 'gold', () => {
      showAtlas(e.a);
      links(e);
      $('#proof').scrollIntoView({ block: 'nearest' });
    });
    item.append(open, el('p', e.note));
    panel.append(item);
  }
  const missing = members(row).filter((id) => !covered.has(heroKey(id)));
  if (missing.length)
    panel.append(el('p', names(missing) + '在这组搭配中的作用尚无直接卡面联动证据。', 'note'));
  const detailsBox = el('div', null, 'card-facts');
  for (const uid of members(row)) {
    const id = heroKey(uid), card = cards[id], box = el('details');
    const title = el('summary');
    title.append(portrait(card), el('b', card.name), el('small', '基础 · 觉醒 · 强化', 'end'));
    box.append(title);
    const own = card.rows.find((r) => r.role === '基础')?.text.split('\n') || [];
    for (const r of card.rows) {
      const keyword = r.role === '关键词' && own.includes(r.name);
      if (!keyword && !['基础', '阵营', '觉醒', '强化', '战斗技能'].includes(r.role)) continue;
      const text = el('p');
      text.append(el('b', keyword ? r.name : r.level ? r.level + ' 级' : r.role, 'gold'), document.createTextNode('　' + r.text));
      box.append(text);
    }
    box.append(action('核对卡面与字段出处 ↗', 'gold', () => details(id)));
    detailsBox.append(box);
  }
  panel.append(el('h3', '官方卡面'), detailsBox);
  return panel;
}

function compositions(row) {
  const panel = fold('lineups', '看阵容', '热门前十 · ' + row.lineups.length + ' 套');
  const preview = el('span', null, 'faces');
  for (const id of board.teams[row.lineups[0]].heroes.slice(0, 6)) preview.append(portrait(hero(id)));
  panel.querySelector('summary small').before(preview);
  panel.append(el('p', (board.api ? '按全体玩家的成员相似度分组' : '按阵容相似度分组') +
    '，与终局对照口径不同。当前组合排在最前。', 'muted'));
  const chosen = members(row);
  for (const title of row.lineups) {
    const team = board.teams[title], score = team.metrics;
    const line = el('div', null, 'formation'), heroes = el('div', null, 'members');
    line.append(el('h3', title));
    for (const id of [...chosen, ...team.heroes.filter((n) => !chosen.includes(n))])
      heroes.append(portraitButton(id, chosen.includes(id)));
    line.append(heroes);
    const additions = team.heroes.filter((id) => !chosen.includes(id));
    const more = additions.filter((id) => tested.some((r) => r.eligible.includes(goal) &&
      r.partner === id && sameGroup(r.core, chosen)));
    if (more.length) {
      const options = el('div', null, 'options');
      options.append(el('span', '固定这两人看第三张', 'muted'));
      for (const id of more) options.append(action(hero(id).name + ' ↗', 'gold', () => {
        const i = board.boards[goal].find((i) => sameGroup(members(board.entries[i]), [...chosen, id]));
        selectHand(i, chosen);
      }));
      line.append(options);
    }
    line.append(el('p', [
      formatCount(score.count) + ' 条', '登顶 ' + rate(score.first), '前三 ' + rate(score.top3),
      '平均名次 ' + score.rank.toFixed(2),
    ].join('  ·  '), 'caption'));
    const keys = team.heroes.map(heroKey), included = new Set(chosen.map(heroKey));
    const shared = new Set();
    for (const target of keys.filter((id) => !included.has(id))) {
      const incoming = byCard.get(target).filter((e) => e.relation === 'responds' && e.b === target && included.has(e.a));
      for (const topic of new Set(incoming.map((e) => e.topic))) {
        const sources = new Set(incoming.filter((e) => e.topic === topic).map((e) => e.a));
        if (sources.size < 2) continue;
        sources.forEach((id) => shared.add(id));
        const note = el('p', [...sources].map((id) => cards[id].name).join('、') + '都有' + topic +
          '效果，可共同满足' + cards[target].name + '的触发条件。具体次数与结算顺序待验证。', 'note');
        note.append(action('核对' + cards[target].name + '的卡面 ↗', 'gold', () => details(target)));
        line.append(note);
      }
    }
    const outside = chosen.filter((id) => !row.links.some((i) => [edges[i].a, edges[i].b].includes(heroKey(id))));
    for (const uid of outside) {
      const key = heroKey(uid);
      const options = byCard.get(key).filter((e) => keys.includes(e.a) && keys.includes(e.b) &&
        !(shared.has(key) && e.directed && e.a === key));
      if (options.length) {
        const e = options[0];
        line.append(el('p', '阵容中的其他线索 · ' + pairText(e) + '。' + e.note, 'note'));
      }
    }
    for (const [a, b] of team.chains) {
      const first = edges[a], second = edges[b];
      const chain = el('details', null, 'chain');
      chain.append(el('summary', '事件推导 · ' + pairText(first) + ' → ' + cards[second.b].name),
        el('p', first.note + second.note + ' 实际结算顺序仍待验证。'));
      line.append(chain);
    }
    panel.append(line);
  }
  return panel;
}

function keepRankVisible() {
  const selected = $('#ranking [aria-pressed="true"]');
  if (!selected || $('#board').hidden) return;
  const list = $('#ranking');
  const active = selected.getBoundingClientRect(), bounds = list.getBoundingClientRect();
  if (active.left < bounds.left || active.right > bounds.right)
    list.scrollLeft += active.left - bounds.left;
  if (active.top < bounds.top || active.bottom > bounds.bottom)
    list.scrollTop += active.top - bounds.top;
}

function selectRank(i) {
  openCombo(i);
  keepRankVisible();
  if ($('#combination').getBoundingClientRect().top < 0)
    $('#combination').scrollIntoView({ block: 'start' });
}

function openCombo(i) {
  activeRow = i;
  const row = board.entries[i];
  const choice = forHand(row, hand);
  for (const b of $('#ranking').children) b.setAttribute('aria-pressed', Number(b.dataset.i) === i);
  const button = $('#ranking [aria-pressed="true"]');
  $('#prev').disabled = !button.previousElementSibling;
  $('#next').disabled = !button.nextElementSibling;
  $('#combination').replaceChildren(comparison(row, choice, board.boards[goal].indexOf(i) + 1));
  $('#result-status').textContent = [...document.querySelectorAll('.spotlight h1,.hand-line,.outcome,.match-chart .warning,.explore .missing-trial')]
    .map((e) => e.textContent).join('。');
  if (hand.complete && hand.known.length === 2 && choice.missing.length === 1) {
    const exact = tested.find((r) => sameGroup(members(r), hand.known) && !r.eligible.includes(goal));
    if (exact) {
      const extra = el('details', null, 'original');
      const status = exact.eligible.length ? '仅入' + boardNames[exact.eligible[0]] : '已查未入榜';
      extra.append(el('summary', names(hand.known) + '两人组' + status));
      appendUnranked(extra, exact);
      $('.explore').after(extra);
    }
  }
}

function missingDirection(target) {
  return el('p', '固定' + names(hand.known) + '后，尚未比较有无' + hero(target).name + '。', 'missing-trial');
}

function appendUnranked(box, row) {
  const goals = row.eligible.map((key) => boardNames[key]).join('和');
  const status = row.checked_at
    ? (goals ? '复查达到' + goals + '门槛，未参与原榜排名。' : '复查未达到两榜门槛。')
    : goals ? '已入' + goals + '。' : '仅供核查，不计入推荐。';
  box.append(el('p', '固定' + names(row.core) + '，对照有无' + hero(row.partner).name + '。', 'caption'),
    contrastTable(row), el('p', '差值为包含组减排除组，率差单位为百分点。' + status, 'muted'));
  sampleWarnings(box, row);
}

function emptyResults(other, count) {
  const blank = el('section', null, 'block contrast empty');
  const unranked = hand.terms.length ? board.other.filter(hand.includes) : [];
  if (count) {
    blank.append(el('h2', '原榜暂无匹配'));
    showExtraReviews(blank, true);
    blank.append(
      el('p', '两榜分别筛选，' + boardNames[other] + '有 ' + count + ' 组匹配。'),
      action('查看' + boardNames[other] + ' →', 'gold', () => refresh(other)));
  } else if (hand.complete && unranked.length) {
    blank.append(el('h2', '已查未入榜'));
    for (const r of unranked) {
      const { trial, missing } = forHand(r, hand);
      if (trial) appendUnranked(blank, trial);
      else {
        const more = el('details', null, 'original');
        more.append(el('summary', '查看已有对照 · 有无' + hero(r.partner).name));
        appendUnranked(more, r);
        blank.append(missingDirection(missing[0]), more);
      }
    }
  } else if (!hand.terms.length) {
    blank.append(el('h2', '这个榜单暂无入选组合'));
  } else if (!hand.complete) {
    blank.append(el('h2', '未找到对应组合'), el('p', '请检查英雄名，或试试全名。'));
  } else {
    const inPool = board.rosters.some((ids) => hand.known.every((id) => ids.includes(id)));
    const reason = hand.known.length > 3 ? '本批只比较双卡和三卡组合，试试先挑两位英雄。'
      : inPool ? '这组英雄出现在热门阵容中，尚未做完包含和排除对照。'
      : '本批热门阵容未覆盖这组搭配。';
    blank.append(el('h2', '本批未查到完整对照'), el('p', reason + '缺少对照不能说明组合弱。'));
  }
  const options = el('div', null, 'options');
  for (const id of hand.known) {
    options.append(action('查看' + hero(id).name + '图鉴 ↗', 'gold', () => showAtlas(heroKey(id))));
  }
  if (!hand.known.length) options.append(action('查看卡牌图鉴 →', 'gold', () => showAtlas()));
  options.append(action('清空筛选', 'muted', () => $('#clear').click()));
  blank.append(options);
  return blank;
}

function refresh(nextGoal, keep = false) {
  goal = nextGoal;
  for (const b of document.querySelectorAll('[data-goal]')) b.setAttribute('aria-pressed', b.dataset.goal === goal);
  const query = $('#owned').value.trim();
  hand = readHand(query);
  resolveName();
  $('#clear').hidden = !query;
  const ranking = $('#ranking');
  ranking.replaceChildren();
  const matches = (i) => hand.includes(board.entries[i]);
  const ids = board.boards[goal].filter(matches);
  $('#found').textContent = ids.length + ' 组' + (query ? '匹配' : '入榜');
  $('#sort-label').textContent = '原榜' + labels[goal] + ' ↓';
  for (const i of ids) {
    const row = board.entries[i];
    const pos = board.boards[goal].indexOf(i) + 1;
    const b = action(null, 'ranking-row', () => selectRank(i));
    b.dataset.i = i;
    const icons = el('span', null, 'faces');
    for (const id of members(row)) icons.append(portrait(hero(id)));
    const label = el('span', null, 'rank-name');
    label.append(nameList(row));
    const { trial, missing } = forHand(row, hand);
    if (missing.length === 1) {
      b.classList.add('by-hand');
      label.append(el('b', '缺' + names(missing), 'missing-name'),
        el('small', handDelta(trial), trial?.delta[goal] < 0 ? 'negative' : 'hand-delta'));
    } else if (!missing.length && hand.known.length && hand.complete) {
      label.append(el('small', '已集齐', 'hand-delta'));
    }
    const risk = riskText(trial);
    if (risk) label.append(el('small', risk, 'risk'));
    const score = el('strong', rate(row.present[goal]));
    if (trial?.checked_at && trial.present[goal] !== row.present[goal]) score.prepend(el('small', '原榜'));
    b.append(el('span', String(pos).padStart(2, '0'), 'position'), icons, label, score);
    ranking.append(b);
  }
  if (ids.length) {
    selectRank(keep && ids.includes(activeRow) ? activeRow : ids[0]);
  } else {
    $('#prev').disabled = $('#next').disabled = true;
    const other = goal === 'first' ? 'top3' : 'first';
    const count = board.boards[other].filter(matches).length;
    $('#combination').replaceChildren(emptyResults(other, count));
    $('#result-status').textContent = $('.empty h2').textContent;
  }
}

function initBoard() {
  document.title = '弈研录 · 万象棋实战组合';
  $('#subtitle').textContent = '王者万象棋';
  $('nav').hidden = false;
  $('#show-board').onclick = () => showBoard();
  $('#show-atlas').onclick = () => showAtlas();
  window.addEventListener('resize', keepRankVisible);
  $('#owned').oninput = (event) => {
    if (!event.isComposing) refresh(goal, true);
  };
  for (const [id, step] of [['#prev', 'previousElementSibling'], ['#next', 'nextElementSibling']])
    $(id).onclick = () => {
      const b = $('#ranking [aria-pressed="true"]')[step];
      if (!b) return;
      selectRank(Number(b.dataset.i));
    };
  $('#clear').onclick = () => {
    $('#owned').value = '';
    refresh(goal);
    $('#owned').focus();
  };
  for (const b of document.querySelectorAll('[data-goal]')) b.onclick = () => refresh(b.dataset.goal);
  const { scope, coverage: c } = board;
  const source = board.api
    ? '万象棋大数据公开 API。热门阵容按全体玩家的成员相似度分组。终局对照使用英雄条件检索。' +
      [scope.season, scope.mode, scope.segment].join('、') + '沿用检索器默认值，接口未确认实际分段或统计截止时间。'
    : '万象棋大数据公开检索器。数据按快照所记的日期与口径展示。';
  $('#method div').append(
    el('p', [version, '近 ' + scope.days + ' 天', scope.date].join(' · ')),
    el('p', source),
    el('p', '从 ' + c.lineups + ' 套阵容提取 ' + c.candidates + ' 个候选，实测 ' + board.tested +
      ' 个方向。两榜去重共 ' + c.ranked + ' 组，涉及 ' + c.ranked_lineups + ' 套阵容。' +
      c.triples + ' 个入榜三人组中有 ' + c.reviewed + ' 个做过换位复查。' +
      '入榜组合共 ' + c.hands + ' 种只缺一位的情况，其中 ' + c.answered + ' 种查过对应方向。'),
    el('p', '仅比较本批查过的搭档。包含与排除两组各至少 ' + board.min_sample + ' 条，包含组指标高于六人均分基线（登顶约 16.67%，前三 50%），并比排除组高至少 ' + board.min_gap + ' 个百分点。两榜独立筛选，按对应比率降序。'),
    el('p', '一组样本量达到另一组的 5 倍时会提示。不同终局的经济、成型时点和觉醒人数可能不同。联动来自卡面文字，实际触发和收益仍待验证。'),
    el('p', (scope.screened ? '先按热门阵容和卡面线索初筛，再查排除组，可能高估差异。' : '') +
      '这是研究筛选门槛，不能据此判定统计显著性。不同查询可能覆盖相同终局，样本不能相加。')
  );
  showBoard();
  refresh(goal);
}
