import argparse
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime
import json
from math import isfinite
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from http.client import HTTPException

from catalog import URLS, digest, fetch, label, load_catalog, require
from explorer import leaderboard, network, page
from knowledge import describe, guide
from mechanics import discover, matched_evidence
from public_api import API, MAX_TRIALS, ZONE
from research import (GOALS, LABELS, MIN_GAP, MIN_SAMPLE, connect, followup_plans, missing_hands, partner_summary,
                      possible_rank, possible_rate, rank_trials, screening_table)
from updates import EXPLORER, LOCAL, collect, next_plan, validate_directions


@dataclass(frozen=True)
class Metrics:
    count: int
    first: float
    top3: float
    rank: float

    def __post_init__(self):
        require(type(self.count) is int and self.count > 0, '缺少有效样本')
        require(all(type(x) in (int, float) for x in (self.first, self.top3, self.rank))
                and 0 <= self.first <= self.top3 <= 100 and 1 <= self.rank <= 6,
                '请检查登顶率、前三率和平均名次')
        require(possible_rank(self.first / 100, self.top3 / 100, self.rank),
                '平均名次与六人制登顶率、前三率不相容')

    @classmethod
    def read(cls, values, where, digits):
        require(isinstance(values, list) and len(values) == 4, f'{where} 须有四项统计指标')
        try:
            result = cls(*values)
        except ValueError as error:
            raise ValueError(f'{where} {error}') from error
        for name, rate in (('登顶率', result.first), ('前三率', result.top3)):
            require(possible_rate(result.count, rate / 100, digits),
                    f'{where} {name}与样本量不符，无法还原整数人数')
        return result

    def row(self, digits):
        return f'{self.count} | {self.first:.{digits}f}% | {self.top3:.{digits}f}% | {self.rank:.2f}'


def check_weighted(base, row, where):
    yes, no = row['present'], row['absent']
    # 核心和分组分别四舍五入，合计允许一个末位单位。
    for i, (name, tolerance) in enumerate((('登顶率', 0.01), ('前三率', 0.01), ('平均名次', 0.0001)), 1):
        weighted = (yes[0] * yes[i] + no[0] * no[i]) / base[0]
        require(abs(weighted - base[i]) <= tolerance + 1e-12,
                f'{where} 包含组和排除组的加权{name}与初筛核心不一致')


def check_query_times(stats, legacy):
    def read(value):
        require(isinstance(value, str) and value[10:11] == 'T' and value[16:17] == ':',
                '查询时间须包含日期、时分秒和时区')
        stamp = datetime.fromisoformat(value)
        require(stamp.tzinfo == ZONE and stamp.date().isoformat() == stats['date'],
                '查询时间与快照日期或北京时间不一致')
        return stamp

    start = read(stats['started_at']) if 'started_at' in stats else None
    end = read(stats['captured_at']) if 'captured_at' in stats else None
    require(not start or not end or start <= end, '采集结束时间早于开始时间')

    def check(value, where):
        try:
            at = read(value)
            require((not start or start <= at) and (not end or at <= end), '查询时间超出采集范围')
        except ValueError as error:
            raise ValueError(f'{where} {error}') from error

    if 'lineups_at' in stats:
        check(stats['lineups_at'], 'lineups_at')
    for i, row in enumerate(stats.get('screens', []), 1):
        require(isinstance(row, dict), f'screens 第 {i} 行必须是对象')
        check(row.get('at'), f'screens 第 {i} 行 at')
    if not legacy:
        for i, row in enumerate(stats['contrasts'], 1):
            for k in ('present_at', 'absent_at'):
                check(row.get(k), f'contrasts 第 {i} 行 {k}')


def analyse(stats, heroes, tags):
    date.fromisoformat(stats['date'])
    for key in ('season', 'mode', 'segment', 'version'):
        label(stats[key])
    require(type(stats['days']) is int and stats['days'] > 0, '无效统计窗口')
    require(isinstance(stats['lineups'], list), 'lineups 必须是数组')
    require(isinstance(stats.get('screens', []), list), 'screens 必须是数组')
    require(stats['source'] in (EXPLORER, API, LOCAL) and stats['mode'] == '万象大赛',
            '目前只支持万象大赛检索器和本地终局快照')
    names = {}
    for uid, card in heroes.items():
        name = card['name']
        require(name not in names, f'同版本英雄重名，无法匹配 {name}')
        names[name] = uid
    validate_directions(stats, names)
    digits = 1
    if stats['source'] == API:
        # 旧快照只有批次截止时间，未记录逐行查询时间，百分数仅保留一位。
        legacy = not any(k in stats for k in ('started_at', 'lineups_at', 'requests', 'screens')) and not any(
            'present_at' in r or 'absent_at' in r for r in stats['contrasts'])
        check_query_times(stats, legacy)
        digits = 1 if legacy else 2

    def resolve(members):
        require(isinstance(members, list) and members, '空英雄列表')
        for name in members:
            require(name in names, f'当前版本无法映射英雄 {name}')
        require(len(set(members)) == len(members), '英雄重复或包含与排除条件冲突')
        return tuple(names[n] for n in members)

    rosters, results = {}, {}
    for i, team in enumerate(stats['lineups'], 1):
        title = label(team['name'])
        require(title not in rosters, f'阵容重复 {title}')
        rosters[title] = resolve(team['heroes'])
        results[title] = Metrics.read(team.get('metrics'), f'lineups 第 {i} 行', digits)
    candidates = discover(rosters, heroes, tags)
    require(candidates, '没有可研究的双卡或三卡组合')
    screened, cores = {}, {}
    for i, screen in enumerate(stats.get('screens', []), 1):
        where = f'screens 第 {i} 行'
        core = tuple(sorted(resolve(screen['core'])))
        require(stats['source'] == API and len(core) <= 2 and core not in cores
                and screen['goal'] in GOALS, f'{where} 初筛核心重复或口径错误')
        base = Metrics.read(screen.get('base'), f'{where} base', digits)
        cores[core] = screen['base']
        require(isinstance(screen.get('partners'), list), f'{where} partners 必须是数组')
        for j, member in enumerate(screen['partners'], 1):
            location = f'{where} partners 第 {j} 行'
            partner, = resolve([member['hero']])
            values = Metrics.read(member.get('metrics'), location, digits)
            level = member.get('avg_level')
            require(level is None or type(level) in (int, float) and isfinite(level) and level >= 0,
                    f'{location} 初筛平均等级无效')
            require(tuple(sorted((*core, partner))) in candidates and (core, partner) not in screened
                    and values.count <= base.count, f'{location} 初筛搭档或样本量无效')
            screened[core, partner] = values, screen['at']
    trials = {}
    for i, row in enumerate(stats['contrasts'], 1):
        where = f'contrasts 第 {i} 行'
        core, partner = tuple(sorted(names[n] for n in row['core'])), names[row['partner']]
        key = (core, partner)
        group = tuple(sorted([*core, partner]))
        require(group in candidates, f'{where} 对照不属于热门阵容 {row["core"]}')
        yes = Metrics.read(row.get('present'), f'{where} present', digits)
        no = Metrics.read(row.get('absent'), f'{where} absent', digits)
        trials[key] = (yes, no)
        if cores:
            require(screened.get(key) == (yes, row.get('present_at')), f'{where} 包含组与初筛结果不一致')
            if yes.count + no.count == cores[core][0]:
                check_weighted(cores[core], row, where)
        candidates[group].setdefault('tested_partners', []).append(row['partner'])
    return rosters, results, candidates, trials


def check_scope(stats, review):
    fields = ('version', 'date', 'days', 'season', 'mode', 'segment', 'source')
    require(stats['source'] == API and all(stats[k] == review[k] for k in fields),
            '后续查询与主批的版本、日期、窗口、模式、分段或来源不一致')
    start = datetime.fromisoformat(review['started_at'])
    end = datetime.fromisoformat(review['captured_at'])
    require(datetime.fromisoformat(stats['captured_at']) <= start <= end
            and start.date() == end.date() == date.fromisoformat(stats['date']), '后续查询时间顺序无效')
    require(not review.get('screens') and not review.get('skipped'), '后续批次须为完整的指定计划查询')


def directions(rows):
    return {(frozenset(row['core']), row['partner']) for row in rows}


def review_plans(stats, study, heroes):
    plans = followup_plans(stats, study, MAX_TRIALS)
    if plans or stats['source'] != API:
        return 'followups', plans
    tasks = missing_hands(study, heroes)
    return 'hands', [dict(version=stats['version'], contrasts=tasks[i:i+MAX_TRIALS])
                     for i in range(0, len(tasks), MAX_TRIALS)]


def verify_followup(stats, review, heroes, tags, edges):
    check_scope(stats, review)
    _, _, candidates, trials = analyse(review, heroes, tags)
    included = {}
    for i, row in enumerate(review['contrasts'], 1):
        require('present_at' in row and 'absent_at' in row, f'复查 contrasts 第 {i} 行缺少查询时间')
        key = frozenset((*row['core'], row['partner']))
        group = row['present'], row['present_at']
        require(included.setdefault(key, group) == group, '同组三人的复查包含组或查询时间不一致')
    connect(candidates, edges)
    return rank_trials(review, candidates, trials, False)['comparisons']


def supplement(stats, extra, heroes, tags, candidates, trials):
    check_scope(stats, extra)
    require(stats.get('screens') and stats['lineups'] == extra['lineups'],
            '补查的阵容榜已变化或缺少初筛，请单独构建')
    _, _, _, more = analyse(extra, heroes, tags)
    require(more and not trials.keys() & more.keys(), '补查为空或方向重复')
    screens = {frozenset(s['core']): s for s in stats['screens']}
    for i, row in enumerate(extra['contrasts'], 1):
        where = f'补查 contrasts 第 {i} 行'
        require('present_at' in row and 'absent_at' in row, f'{where} 缺少包含组或排除组查询时间')
        screen = screens.get(frozenset(row['core']))
        require(screen and any(p['hero'] == row['partner'] and p['metrics'] == row['present']
                               for p in screen['partners']), f'{where} 包含组与初筛不一致，请单独构建')
        require(row['present'][0] + row['absent'][0] == screen['base'][0],
                f'{where} 样本与初筛总数不一致，请单独构建')
        check_weighted(screen['base'], row, where)
    for core, partner in more:
        group = tuple(sorted((*core, partner)))
        candidates[group].setdefault('tested_partners', []).append(heroes[partner]['name'])
    trials.update(more)
    return dict(stats, contrasts=stats['contrasts'] + extra['contrasts'])


@contextmanager
def input_context(path):
    try:
        yield
    except KeyError as error:
        raise ValueError(f'{path} 缺少字段 {error}') from error
    except (ValueError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError(f'{path} {error}') from error


def merge_batches(stats, paths, heroes, tags, edges, candidates, trials, outputs):
    batches = []
    for path in paths:
        with input_context(path):
            batch = json.loads(path.read_bytes())
            check_scope(stats, batch)
            validate_directions(batch, {hero['name'] for hero in heroes.values()})
            batches.append((path, batch))
    batches.sort(key=lambda item: datetime.fromisoformat(item[1]['started_at']))
    combined = stats
    study = rank_trials(stats, candidates, trials, stats['source'] == LOCAL)
    reviews, checked, supplements = [], [], []
    last = stats.get('captured_at')
    for path, batch in batches:
        with input_context(path):
            require(datetime.fromisoformat(last) <= datetime.fromisoformat(batch['started_at']),
                    '后续批次采集时间重叠，请单独构建')
            last = batch['captured_at']
            kind, plans = review_plans(combined, study, heroes)
            actual = directions(batch['contrasts'])
            if any(actual == directions(plan['contrasts']) for plan in plans):
                rows = verify_followup(stats, batch, heroes, tags, edges)
                filename = f'review-{len(reviews) + 1}.json' if reviews else 'review.json'
                checked.extend(dict(r, checked_at=last, review_file=filename) for r in rows)
                reviews.append(dict(file=filename, captured_at=last, count=len(rows), kind=kind))
            else:
                prior = directions(combined['contrasts']) | {
                    (frozenset(heroes[i]['name'] for i in r['core']), heroes[r['partner']]['name']) for r in checked}
                require(not actual & prior, '复查须完整执行一份尚未完成的计划，不能重复或拆分同一组')
                combined = supplement(combined, batch, heroes, tags, candidates, trials)
                study = rank_trials(combined, candidates, trials, False)
                filename = f'supplement-{len(supplements) + 1}.json'
                supplements.append(dict(file=filename, captured_at=last, count=len(batch['contrasts'])))
            outputs[filename] = batch
            if reviews:
                study['review'] = dict(captured_at=reviews[-1]['captured_at'], batches=reviews, comparisons=checked)
    if supplements:
        study['supplements'] = supplements
    study['scope']['captured_at'] = last
    if stats['source'] == API:
        study['scope'].update(lineup_scope='allPlayers', grouping='rosterSimilarity', segment_confirmed=False)
    kind, plans = review_plans(combined, study, heroes)
    study['pending_reviews'] = []
    outputs['followups.json'] = dict(version=stats['version'], contrasts=[])
    for i, plan in enumerate(plans, 1):
        name = f'{kind}.json' if i == 1 else f'{kind}-{i}.json'
        outputs[name] = plan
        study['pending_reviews'].append(dict(file=name, count=len(plan['contrasts']), kind=kind))
    ranked = [r for r in study['comparisons'] if r['eligible']]
    groups = {frozenset((*r['core'], r['partner'])) for r in ranked}
    hands = sum(map(len, groups))
    study['coverage'] = dict(candidates=len(candidates), lineups=len(stats['lineups']),
                             ranked=len(groups), ranked_lineups=len({l for r in ranked for l in r['lineups']}),
                             triples=sum(len(group) == 3 for group in groups),
                             reviewed=sum(b['count']//2 for b in reviews if b['kind'] == 'followups'),
                             hands=hands, answered=hands-len(missing_hands(study, heroes)))
    return combined, study


def render(stats, heroes, index, edges, results, candidates, study, plan, subset):
    trials = study['comparisons']
    local = stats['source'] == LOCAL
    digits = 2 if stats['source'] == API else 1
    origin = ('本地战绩按相同终局成员分组，取样本数前十。对照使用全部输入记录。'
              if local else '万象棋大数据公开 API。热门阵容按全体玩家的成员相似度分组。'
              '终局对照按英雄条件检索，版本与天数来自请求。'
              f"赛季、模式和分段沿用检索器默认值（{stats['season']}、{stats['mode']}、{stats['segment']}），"
              '接口未确认实际分段和统计截止时间。'
              if stats['source'] == API else '万象棋大数据公开页面采集。' if stats.get('captured_at')
              else '万象棋大数据手工记录。')
    links = '' if local else (f"[条件检索]({EXPLORER}) · "
                              "[热门阵容](https://www.datawxq.com/lineups) · ")
    population = '' if stats['source'] == API else f"{stats['mode']}，{stats['segment']}，"
    title = stats['version'] if stats['source'] == API else f"{stats['season']} {stats['version']}"
    lines = [f"# {title} 组合研究", '',
             f"{stats['date']} 记录，{population}最近 {stats['days']} 天。",
             '精简官方样本。' if subset else '使用本批官方目录。',
             origin,
             '终局分组不代表因果。未控制经济、成型时点或觉醒数量。',
             '自有样本可能很少或有选择偏差，不用于推荐强度。' if local else '不同查询的滚动窗口可能有差异。各组样本不可相加。', '',
             links + f"[官方英雄]({URLS['heroCards']}) · [玩家攻略]({URLS['teams']})", '',
             '## 热门阵容样本', '', '| 阵容 | 样本 | 登顶率 | 前三率 | 平均名次 |',
             '|---|---:|---:|---:|---:|']
    for title, score in results.items():
        lines.append(f'| {title} | {score.row(digits)} |')
    lines += ['', f'共提取 {len(candidates)} 个不同的双卡和三卡候选。未查组合见 candidates.json。']
    if stats.get('screens'):
        screens = stats['screens']
        lines += ['', f"初筛 {len(screens)} 组核心、{sum(len(s['partners']) for s in screens)} 个搭档方向。"
                  f'完成 {len(trials)} 组对照。初筛批的包含组来自搭档行，排除组为独立查询。',
                  '先筛选再比较可能高估差异。初筛和对照使用同一窗口，不构成独立复验。']
        if study.get('supplements'):
            total = sum(batch['count'] for batch in study['supplements'])
            lines += ['', f'其中 {total} 组为补查，分别查询包含与排除条件。'
                      '包含组指标及分组样本总数与初筛核对一致，未累加样本。', '']
            for batch in study['supplements']:
                lines.append(f"- `{batch['file']}` 共 {batch['count']} 组，北京时间 {batch['captured_at'][11:19]} 完成。")
    if not local and trials:
        lines += ['', '## 实战榜单', '',
                  f'两组各至少 {MIN_SAMPLE} 条，包含组的对应指标超过六人均分基线，'
                  f'且比排除组高至少 {MIN_GAP} 个百分点。按包含组对应比率降序，同组合每榜仅列一次。'
                  '门槛用于筛选选题，不代表统计显著或全服排名。']
        coverage = study['coverage']
        lines += ['', f"去重后共 {coverage['ranked']} 组，覆盖 {coverage['ranked_lineups']}/{coverage['lineups']} 套热门阵容。"
                  f"入榜三卡组合 {coverage['triples']} 组，其中 {coverage['reviewed']} 组已换位复查。"
                  f"若只缺一位成员，已有 {coverage['answered']}/{coverage['hands']} 种情况查过对应方向。"
                  '相近的名次可能随窗口和样本改变，不能认定排在前面的组合一定更强。']
        if stats.get('screens'):
            lines += partner_summary(study, heroes)
        for goal, positions in study['boards'].items():
            lines += ['', f'### {LABELS[goal]}', '']
            if not positions:
                lines.append('本批没有达到条件的组合。')
                continue
            lines += ['| 固定核心 | 对照搭档 | 包含组样本 | 登顶率 | 前三率 | 平均名次 | 对应差值（百分点） |',
                      '|---|---|---:|---:|---:|---:|---:|']
            for i in positions:
                entry = study['comparisons'][i]
                sample = stats['contrasts'][i]
                score = Metrics(**entry['present'])
                lines.append(f"| {' ＋ '.join(sample['core'])} | {sample['partner']} | "
                             f"{score.row(digits)} | {entry['delta'][goal]:+.{digits}f} |")
    if 'review' in study:
        review = study['review']
        lines += ['', '## 换位与手牌对照', '',
                  '同批内相同组合共用包含组，分别排除不同英雄。不同批次的样本可能变化。某方向上榜不代表换位后仍有优势。'
                  '复查与主批窗口重叠，不合并样本，也不改变上方排名。', '']
        for batch in review['batches']:
            purpose = '三人组换位' if batch['kind'] == 'followups' else '补齐手牌方向'
            lines.append(f"- `{batch['file']}` {purpose}，共 {batch['count']} 个方向，北京时间 {batch['captured_at'][11:19]} 完成。")
        lines += ['',
                  '| 固定核心 | 搭档 | 包含 / 排除样本 | 登顶率（有 / 无） | 差值（百分点） | 前三率（有 / 无） | 差值（百分点） | 批次与提示 |',
                  '|---|---|---:|---:|---:|---:|---:|---|']
        for entry in review['comparisons']:
            core_name = ' ＋ '.join(heroes[i]['name'] for i in entry['core'])
            yes, no, diff = (entry[k] for k in ('present', 'absent', 'delta'))
            note = entry['review_file']
            if min(yes['count'], no['count']) < MIN_SAMPLE:
                note += ' · 样本不足'
            if entry.get('imbalance'):
                note += f" · 失衡 {entry['imbalance']:.1f} 倍"
            lines.append(f"| {core_name} | {heroes[entry['partner']]['name']} | {yes['count']} / {no['count']} | "
                         f"{yes['first']:.2f}% / {no['first']:.2f}% | {diff['first']:+.2f} | "
                         f"{yes['top3']:.2f}% / {no['top3']:.2f}% | {diff['top3']:+.2f} | {note} |")
    if study['pending_reviews']:
        lines += ['', '## 待查方向', '',
                  '先安排三人组换位，再补齐其余手牌方向。下列文件只包含计划，不计入现有对照或排名。', '']
        for batch in study['pending_reviews']:
            purpose = '三人组换位' if batch['kind'] == 'followups' else '补齐手牌方向'
            lines.append(f"- `{batch['file']}` {purpose}，共 {batch['count']} 个方向。")
    paths = [chain for item in candidates.values() for chain in item['chains']]
    if paths:
        lines += ['', '## 三卡事件线索', '', '以下路径只说明同一事件的触发条件可衔接，不能证明每次都会触发。']
        for a, b in paths:
            left, right = edges[a], edges[b]
            names = [heroes[int(k.split(':')[1])]['name'] for k in (left['a'], left['b'], right['b'])]
            lines += ['', f"- **{' → '.join(names)}**　{left['note']}{right['note']}"]
    lines += ['', '## 条件对照', '', '固定核心英雄，比较终局包含或排除指定搭档的两组样本。差值为包含组减排除组。']
    if stats.get('skipped'):
        lines += ['', f"有 {len(stats['skipped'])} 组缺少可比样本或未入榜，详见 stats.json 的 skipped。"]
    if not trials:
        lines += ['', '缺少对照，仅列候选。']
    for entry in trials:
        partner = entry['partner']
        ids = (*entry['core'], partner)
        yes, no = Metrics(**entry['present']), Metrics(**entry['absent'])
        title = ' ＋ '.join(heroes[i]['name'] for i in ids)
        name = heroes[partner]['name']
        lines += ['', f'### {title}', '', f"相关阵容有{'、'.join(entry['lineups'])}。", '',
                  '| 条件 | 样本 | 登顶率 | 前三率 | 平均名次 |', '|---|---:|---:|---:|---:|',
                  f'| 包含{name} | {yes.row(digits)} |', f'| 排除{name} | {no.row(digits)} |', '',
                  f"登顶率相差 {entry['delta']['first']:+.{digits}f} 个百分点，前三率相差 "
                  f"{entry['delta']['top3']:+.{digits}f} 个百分点。平均名次差 {entry['delta']['rank']:+.2f}，负值更靠前。"]
        if entry.get('partner_level') is not None:
            lines += [f"初筛时{name}的终局平均等级为 {entry['partner_level']:.1f}，不能推断启动等级。"]
        if entry.get('imbalance'):
            lines += [f"两组样本量相差较大，较大组为较小组的 {entry['imbalance']:.1f} 倍。小组结果更易受少量样本影响。"]
        if entry.get('count_gap'):
            total = yes.count + no.count
            lines += ['', f"注意，核心组合独立查询为 {entry['core_count']} 条，两组共 {total} 条，"
                      f"相差 {abs(entry['count_gap'])} 条。原因未确认，不合并计算。"]
        if not local and yes.first < 100 / 6 and yes.top3 < 50:
            lines.append('两项均低于基线（六人均分假设），暂缓推荐。')
        elif not local and not entry['eligible']:
            lines.append('两组中至少一组样本不足，或表现未达到入榜条件，保留为研究记录。')
        lines += ['', '**机制推导与待验证问题**', '']
        paths = {i: {'desc'} for i in ids}
        if entry['coverage'] == 'partial':
            lines.append('卡面只支持其中两名英雄的联系，第三名的作用待核实。')
        if not entry['links']:
            lines.append('尚未匹配已知机制。')
        for i in entry['links']:
            edge = edges[i]
            a, b = (int(edge[k].split(':')[1]) for k in ('a', 'b'))
            paths[a].add(edge['src'])
            paths[b].add(edge['dst'])
            join = ' → ' if edge['directed'] else ' ＋ '
            lines.append(f"- {heroes[a]['name']}{join}{heroes[b]['name']}。{edge['note']}")
        lines += ['', '**官方卡面证据**', '']
        for uid in ids:
            for row in index['heroCards', uid]['entries']:
                if row['path'] in paths[uid]:
                    lines.append(f"- {heroes[uid]['name']}（{uid}）`{row['path']}` {' '.join(row['text'].split())}")
    lines += screening_table(stats, plan)
    return '\n'.join(lines) + '\n'


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def save(db, provenance, cards, teams, index, tags, rosters, candidates, trials, study):
    db.executescript('''
        CREATE TABLE snapshot(metadata TEXT);
        CREATE TABLE cards(kind TEXT, id INTEGER, name TEXT, raw TEXT, PRIMARY KEY(kind,id));
        CREATE TABLE knowledge(kind TEXT, id INTEGER, detail TEXT, PRIMARY KEY(kind,id));
        CREATE TABLE guides(id TEXT PRIMARY KEY, raw TEXT);
        CREATE TABLE evidence(hero INTEGER, tag TEXT, field TEXT, quote TEXT, PRIMARY KEY(hero,tag));
        CREATE TABLE rosters(name TEXT, hero INTEGER, PRIMARY KEY(name,hero));
        CREATE TABLE candidates(ids TEXT PRIMARY KEY, detail TEXT);
        CREATE TABLE contrasts(core TEXT, partner INTEGER, present TEXT, absent TEXT, PRIMARY KEY(core,partner));
        CREATE TABLE performance(batch TEXT, ordinal INTEGER, detail TEXT, PRIMARY KEY(batch,ordinal));
        CREATE TABLE rankings(goal TEXT, position INTEGER, ordinal INTEGER, PRIMARY KEY(goal,position));
    ''')
    db.execute('INSERT INTO snapshot VALUES (?)', (encode(provenance),))
    db.executemany('INSERT INTO cards VALUES (?,?,?,?)',
                   ((k, i, c['name'], encode(c)) for (k, i), c in cards.items()))
    db.executemany('INSERT INTO knowledge VALUES (?,?,?)',
                   ((kind, uid, encode(item)) for (kind, uid), item in index.items()))
    db.executemany('INSERT INTO guides VALUES (?,?)', ((k, encode(t)) for k, t in teams.items()))
    db.executemany('INSERT INTO evidence VALUES (?,?,?,?)',
                   ((i, tag, *pair) for i, found in tags.items() for tag, pair in found.items()))
    db.executemany('INSERT INTO rosters VALUES (?,?)', ((n, i) for n, ids in rosters.items() for i in ids))
    db.executemany('INSERT INTO candidates VALUES (?,?)',
                   ((encode(ids), encode(item)) for ids, item in candidates.items()))
    db.executemany('INSERT INTO contrasts VALUES (?,?,?,?)',
                   ((encode(core), partner, encode(vars(yes)), encode(vars(no)))
                    for (core, partner), (yes, no) in trials.items()))
    if study:
        for batch, data in [('main', study), ('review', study.get('review', {}))]:
            db.executemany('INSERT INTO performance VALUES (?,?,?)',
                           ((batch, i, encode(row)) for i, row in enumerate(data.get('comparisons', []))))
        db.executemany('INSERT INTO rankings VALUES (?,?,?)',
                       ((goal, pos, i) for goal, ids in study['boards'].items() for pos, i in enumerate(ids, 1)))


def build(args):
    out = args.out
    manifest, hashes, cards, teams = load_catalog(args.folder)
    heroes = {i: c for (kind, i), c in cards.items() if kind == 'heroCards'}
    index = {key: describe(key[0], card) for key, card in cards.items()}
    tags = {i: matched_evidence(index['heroCards', i]['entries']) for i in heroes}
    stats = study = None
    rosters, results, candidates, trials = {}, {}, {}, {}
    texts = {'knowledge.md': guide(index, manifest['version'])}
    outputs = {'knowledge.json': {'version': manifest['version'], 'cards': [
        dict(kind=k, id=i, **item) for (k, i), item in index.items()]}}
    edges = network(index, cards, tags)
    outputs['links.json'] = {'version': manifest['version'], 'edges': edges}
    if args.command != 'knowledge':
        with input_context(args.stats if args.command == 'build' else (args.matches or '更新快照')):
            if args.command == 'build':
                stats = json.loads(args.stats.read_bytes())
            else:
                stats = collect(args, manifest, heroes, edges)
            require(stats['version'] == manifest['version'], '卡牌和统计的版本不一致')
            rosters, results, candidates, trials = analyse(stats, heroes, tags)
        connect(candidates, edges)
        combined, study = merge_batches(stats, getattr(args, 'related', []), heroes, tags, edges,
                                        candidates, trials, outputs)
        plan = next_plan(combined, candidates)
        texts['report.md'] = render(combined, heroes, index, edges, results, candidates,
                                    study, plan, manifest.get('subset'))
        outputs.update({'stats.json': stats, 'queries.json': plan,
                        'performance.json': study,
                        'candidates.json': list(candidates.values())})
    board = leaderboard(study, rosters, results, candidates)
    texts['index.html'] = page(args.folder, manifest['version'], index, cards, edges, board)
    provenance = {'catalog': manifest, 'sha256': hashes, 'stats': stats, 'review': outputs.get('review.json'),
                  'supplements': [value for key, value in outputs.items() if key.startswith('supplement-')],
                  'additional_reviews': [value for key, value in outputs.items() if key.startswith('review-')],
                  'page_sha256': digest(texts['index.html'].encode()),
                  'program': {f: digest(Path(__file__).with_name(f).read_bytes())
                              for f in ('catalog.py', 'knowledge.py', 'facets.py', 'mechanics.py',
                                        'explorer.py', 'explorer.html', 'board.js', 'board.css', 'event_links.py',
                                        'wxq.py', 'matches.py', 'updates.py', 'public_api.py', 'research.py', 'dom.js')}}
    target = out / digest(encode(provenance).encode())[:20]
    out.mkdir(parents=True, exist_ok=True)
    artifacts = ('study.sqlite', *texts, *outputs)
    if target.exists():
        checks = json.loads((target / 'checksums.json').read_bytes())
        require(isinstance(checks, dict) and checks.keys() == set(artifacts), f'{target} 构建清单不匹配')
        for filename in artifacts:
            path = target / filename
            error = f'{path} 与当前构建不一致，请用 --out 指定新目录重建'
            require(path.is_file(), error)
            raw = path.read_bytes()
            require(digest(raw) == checks[filename], error)
            if filename in texts:
                require(raw == texts[filename].encode(), error)
            elif filename in outputs:
                require(encode(json.loads(raw)) == encode(outputs[filename]), error)
        uri = (target / 'study.sqlite').absolute().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as cached:
            require(cached.execute('SELECT metadata FROM snapshot').fetchall() == [(encode(provenance),)],
                    f'{target} 的 SQLite 快照与当前构建身份不一致')
    else:
        with TemporaryDirectory(dir=out) as tmp:
            stage = Path(tmp)
            db = sqlite3.connect(stage / 'study.sqlite')
            try:
                with db:
                    save(db, provenance, cards, teams, index, tags, rosters, candidates, trials, study)
            finally:
                db.close()
            for filename, text in texts.items():
                (stage / filename).write_text(text, encoding='utf-8')
            for filename, value in outputs.items():
                (stage / filename).write_text(json.dumps(value, ensure_ascii=False, indent=2)
                                              + '\n', encoding='utf-8')
            checks = {name: digest((stage / name).read_bytes()) for name in artifacts}
            (stage / 'checksums.json').write_text(encode(checks) + '\n')
            stage.rename(target)
    print(target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='万象棋组合研究')
    commands = parser.add_subparsers(dest='command', required=True)
    sync = commands.add_parser('fetch', help='保存当前腾讯官方目录')
    sync.add_argument('folder', type=Path)
    sync.add_argument('--version', required=True, help='人工确认的补丁标识')
    knowledge = commands.add_parser('knowledge', help='仅从本地官方快照整理机制资料')
    knowledge.add_argument('folder', type=Path)
    knowledge.add_argument('--out', type=Path, default=Path('build'))
    study = commands.add_parser('build', help='从本地目录和统计文件生成研究报告')
    study.add_argument('folder', type=Path)
    study.add_argument('stats', type=Path)
    study.add_argument('related', type=Path, nargs='*', help='可选的同日换位复查及新方向补查快照')
    study.add_argument('--out', type=Path, default=Path('build'))
    update = commands.add_parser('update', help='更新同版本的实战快照并构建报告')
    update.add_argument('folder', type=Path)
    update.add_argument('plan', type=Path, nargs='?', help='queries.json 或此前的 stats.json，公开 API 省略时自动筛选')
    source = update.add_mutually_exclusive_group(required=True)
    source.add_argument('--matches', type=Path, help='本地战绩 JSON')
    source.add_argument('--datawxq-api', action='store_true', help='串行调用万象棋大数据公开 API，每次间隔至少 5 秒')
    source.add_argument('--authorized-datawxq', action='store_true',
                        help='确认项目已获授权后，使用 ego-browser 读取万象棋大数据公开页面')
    update.add_argument('--out', type=Path, default=Path('build'))
    args = parser.parse_args()
    try:
        if args.command == 'fetch':
            fetch(args.folder, args.version)
        else:
            build(args)
    except (OSError, HTTPException, sqlite3.Error, ValueError, KeyError, TypeError,
            AttributeError, OverflowError) as error:
        parser.error(str(error))
