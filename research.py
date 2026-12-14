from collections import defaultdict
from decimal import Decimal
from itertools import combinations, permutations, zip_longest


MIN_SAMPLE = 500
MIN_GAP = 5
GOALS = {'first': 1, 'top3': 2}
LABELS = {'first': '登顶榜', 'top3': '稳定榜'}
BASELINE = {'first': 100 / 6, 'top3': 50}


def possible_rank(first, top3, rank):
    # 率取 0 到 1。手录率保留百分数一位小数、均名两位，合计舍入偏差最多 0.0075 名。
    return 4 - first - 2 * top3 - 0.008 <= rank <= 6 - 2 * first - 3 * top3 + 0.008


def possible_rate(count, rate, digits):
    # rate 取 0 到 1。最近的整数人数必须落在百分数末位的半个单位内。
    people = count * rate
    return abs(people - round(people)) <= count / (200 * 10 ** digits) + 1e-12


def seed_cores(lineups, limit):
    teams = [t for t in lineups if t['metrics'][0] >= MIN_SAMPLE]
    shortlists = [sorted(teams, key=lambda t: (-t['metrics'][i], t['metrics'][3], -t['metrics'][0]))[:3]
                  for i in GOALS.values()]
    seen = set()
    for pair in zip(*shortlists):
        for goal, team in zip(GOALS, pair):
            for size in (1, 2):
                core = team['leaders'][:size]
                key = frozenset(core)
                if key in seen or len(team['heroes']) <= size:
                    continue
                seen.add(key)
                yield core, goal
                if len(seen) >= limit:
                    return


def choose_partners(screens, linked, limit):
    queues = []
    for row in screens:
        core, metric = row['core'], GOALS[row['goal']]
        eligible = [p for p in row['partners']
                    if MIN_SAMPLE <= p['metrics'][0] <= row['base'][0] - MIN_SAMPLE]
        eligible.sort(key=lambda p: (
            not any(frozenset((hero, p['hero'])) in linked for hero in core),
            -p['metrics'][metric], p['metrics'][3], -p['metrics'][0], p['hero']))
        queues.append([dict(core=core, partner=p['hero']) for p in eligible])
    return [task for group in zip_longest(*queues) for task in group if task][:limit]


def prescreen(screen, values):
    base = screen['base']
    other = base[0] - values[0]
    if min(values[0], other) < MIN_SAMPLE:
        return '样本待补', None
    # shortcut: 同次返回的比率有舍入，仅用于选题，入榜仍须独立查询排除组。
    for goal in sorted(GOALS, key=lambda g: g != screen['goal']):
        metric = GOALS[goal]
        estimate = difference(values[metric], base[metric]) * base[0] / other
        if estimate >= MIN_GAP and values[metric] > BASELINE[goal]:
            return '待排期', (goal != screen['goal'], -estimate)
    return '初筛未达门槛', None


def pending_partners(stats, limit):
    checked = {(frozenset(r['core']), r['partner']) for r in stats['contrasts']}
    queues = []
    for screen in stats['screens']:
        core = screen['core']
        queue = []
        for partner in screen['partners']:
            name, values = partner['hero'], partner['metrics']
            _, priority = prescreen(screen, values)
            if priority is not None and (frozenset(core), name) not in checked:
                queue.append((priority, name))
        queues.append([dict(core=core, partner=name) for _, name in sorted(queue)])
    return [task for group in zip_longest(*queues) for task in group if task][:limit]


def connect(candidates, edges):
    by_pair = defaultdict(list)
    for i, edge in enumerate(edges):
        if edge['a'].startswith('heroCards:') and edge['b'].startswith('heroCards:'):
            pair = tuple(sorted(int(edge[k].split(':')[1]) for k in ('a', 'b')))
            by_pair[pair].append(i)
    for group, item in candidates.items():
        pairs = [pair for pair in combinations(group, 2) if pair in by_pair]
        links = [i for pair in pairs for i in by_pair[pair]]
        reached = {uid for pair in pairs for uid in pair}
        coverage = 'full' if len(reached) == len(group) else 'partial' if links else 'none'
        chains = []
        for a, b in permutations(links, 2):
            first, second = edges[a], edges[b]
            if (first['relation'] == 'activates' and second['relation'] == 'responds'
                    and first['b'] == second['a']
                    and first['a'] != second['b'] and first['topic'] == second['topic']):
                chains.append([a, b])
        item.update(links=links, coverage=coverage, chains=chains)


def difference(a, b):
    return float(Decimal(str(a)) - Decimal(str(b)))


def rank_trials(stats, candidates, trials, local):
    screens = {frozenset(s['core']): s for s in stats.get('screens', [])}
    by_name = {name: uid for group, item in candidates.items() for name, uid in zip(item['heroes'], group)}
    observed = defaultdict(set)
    for (core, partner), pair in trials.items():
        observed[tuple(sorted((*core, partner)))].add(pair[0].count)
    rows = []
    boards = {goal: [] for goal in GOALS}
    for i, sample in enumerate(stats['contrasts']):
        ordered = [by_name[name] for name in sample['core']]
        core, partner = tuple(sorted(ordered)), by_name[sample['partner']]
        yes, no = trials[core, partner]
        group = tuple(sorted((*core, partner)))
        item = candidates[group]
        diff = {key: difference(getattr(yes, key), getattr(no, key)) for key in (*GOALS, 'rank')}
        cohort = screens.get(frozenset(sample['core']))
        total = cohort['base'][0] if cohort else None
        if not cohort and len(observed[core]) == 1:
            total, = observed[core]
        entry = dict(core=ordered, partner=partner,
                     present=vars(yes), absent=vars(no), delta=diff,
                     lineups=item['lineups'], links=item['links'], coverage=item['coverage'],
                     chains=item['chains'], eligible=[])
        for key in ('present_at', 'absent_at'):
            if sample.get(key):
                entry[key] = sample[key]
        ratio = max(yes.count, no.count) / min(yes.count, no.count)
        if ratio >= 5:
            entry['imbalance'] = ratio
        if cohort:
            found = next(p for p in cohort['partners'] if p['hero'] == sample['partner'])
            entry['partner_level'] = found.get('avg_level')
            entry['from_screen'] = sample['present_at'] == cohort['at']
        if total is not None:
            entry.update(core_count=total, count_gap=yes.count + no.count - total)
        rows.append(entry)
        if local or min(yes.count, no.count) < MIN_SAMPLE:
            continue
        for goal in GOALS:
            if getattr(yes, goal) > BASELINE[goal] and diff[goal] >= MIN_GAP:
                entry['eligible'].append(goal)
                boards[goal].append(i)
    for goal, indices in boards.items():
        indices.sort(key=lambda i: (-rows[i]['present'][goal], rows[i]['present']['rank'],
                                    -rows[i]['present']['count'], i))
        distinct = {}
        for i in indices:
            distinct.setdefault(frozenset((*rows[i]['core'], rows[i]['partner'])), i)
        boards[goal] = list(distinct.values())
    scope = {k: stats[k] for k in ('date', 'days', 'mode', 'season', 'segment', 'source', 'version')}
    scope['captured_at'] = stats.get('captured_at')
    scope['screened'] = bool(screens)
    return dict(scope=scope, min_sample=MIN_SAMPLE, min_gap=MIN_GAP, boards=boards, comparisons=rows)


def followup_plans(stats, study, limit):
    tasks = []
    seen = {frozenset((*r['core'], r['partner'])) for r in study.get('review', {}).get('comparisons', [])}
    for i, row in enumerate(study['comparisons']):
        if not row['eligible'] or len(row['core']) != 2:
            continue
        group = frozenset((*row['core'], row['partner']))
        if group in seen:
            continue
        seen.add(group)
        item = stats['contrasts'][i]
        first, second = item['core']
        third = item['partner']
        tasks.extend([dict(core=[first, second], partner=third), dict(core=[first, third], partner=second)])
    size = limit - limit % 2  # 同一三人组的两个方向始终在同批查询。
    return [dict(version=stats['version'], contrasts=tasks[i:i+size]) for i in range(0, len(tasks), size)]


def missing_hands(study, heroes):
    """枚举每个入榜组合只缺一位时，还没有实测的方向。"""
    checked = study['comparisons'] + study.get('review', {}).get('comparisons', [])
    seen = {(frozenset(r['core']), r['partner']) for r in checked}
    tasks = []
    for row in study['comparisons']:
        if not row['eligible']:
            continue
        group = [*row['core'], row['partner']]
        for partner in group:
            core = [uid for uid in group if uid != partner]
            key = frozenset(core), partner
            if key not in seen:
                tasks.append(dict(core=[heroes[uid]['name'] for uid in core], partner=heroes[partner]['name']))
                seen.add(key)
    return tasks


def partner_summary(study, heroes):
    grouped = defaultdict(list)
    for row in study['comparisons']:
        grouped[frozenset(row['core'])].append(row)
    if not grouped:
        return []
    lines = ['', '### 固定核心后，哪些搭档值得看', '',
             '只在达到对应榜单门槛的搭档中比较。包含组比率描述一起出现时的表现，'
             '差值描述有无该搭档的差距，单位为百分点。各搭档可能出现在同一局，不能把差值当成换牌收益。'
             '标有 † 的对照中，一组样本量达到另一组的 5 倍。', '',
             '| 固定核心 | 已查搭档数 | 登顶率最高 | 登顶率差值最大 | 前三率最高 | 前三率差值最大 |',
             '|---|---:|---|---|---|---|']
    frequent = []
    for rows in grouped.values():
        core = ' ＋ '.join(heroes[i]['name'] for i in rows[0]['core'])
        cells = [core, str(len(rows))]
        for goal in GOALS:
            eligible = [r for r in rows if goal in r['eligible']]
            for key, fmt in [('present', '{:.2f}%'), ('delta', '{:+.2f}')]:
                if not eligible:
                    cells.append('—')
                    continue
                best = max(eligible, key=lambda r: (r[key][goal], -r['present']['rank'], r['present']['count']))
                mark = ' †' if best.get('imbalance') else ''
                cells.append(heroes[best['partner']]['name'] + ' ' + fmt.format(best[key][goal]) + mark)
        lines.append('| ' + ' | '.join(cells) + ' |')
        for row in rows:
            if row['eligible'] or row.get('count_gap') or not row.get('core_count'):
                continue
            count, total = row['present']['count'], row['core_count']
            if count * 2 > total:
                frequent.append(f"- 固定{core}，{heroes[row['partner']]['name']}出现在 {count}/{total} 条终局中"
                                f"（{count / total:.1%}）。登顶率差 {row['delta']['first']:+.2f} 个百分点，"
                                f"前三率差 {row['delta']['top3']:+.2f} 个百分点。")
    if frequent:
        lines += ['', '**超过半数终局中出现，但两个榜单均未入选**', '', *frequent]
    return lines


def screening_table(stats, plan):
    if not stats.get('screens'):
        return []
    status = {(frozenset(t['core']), t['partner']): label
              for tasks, label in [(plan['contrasts'], '下轮计划'), (stats['contrasts'], '已对照')]
              for t in tasks}
    lines = ['', '## 搭档初筛明细', '',
             '下表只列终局含搭档的样本。未查排除组时，无法判断有无搭档的差异。'
             '样本太少或按核心总数估计排除组不足时，暂缓查询。'
             f'优先核对初筛目标。两榜都未达到预估差值 {MIN_GAP} 个百分点和超过基线这两个条件时，暂不补查。'
             '实际差值以独立排除查询为准。', '',
             '| 固定核心 | 初筛目标 | 搭档 | 样本 | 登顶率 | 前三率 | 平均名次 | 进度 |',
             '|---|---|---|---:|---:|---:|---:|---|']
    for screen in stats['screens']:
        core = screen['core']
        metric = GOALS[screen['goal']]
        for p in sorted(screen['partners'], key=lambda p: -p['metrics'][metric]):
            n, first, top3, rank = p['metrics']
            label = status.get((frozenset(core), p['hero']))
            if not label:
                label, _ = prescreen(screen, p['metrics'])
            lines.append(f"| {' ＋ '.join(core)} | {LABELS[screen['goal']]} | {p['hero']} | {n} | {first:.2f}% | "
                         f"{top3:.2f}% | {rank:.2f} | {label} |")
    return lines
