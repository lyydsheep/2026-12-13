from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from math import isfinite
from time import sleep
from urllib.request import Request, urlopen

from catalog import require
from research import choose_partners, possible_rank, possible_rate, seed_cores

API = 'https://api.datatft.com/wzwxq'
ZONE = timezone(timedelta(hours=8))
MAX_TRIALS = 10


def metrics(row):
    count, first, top, rank = (row[k] for k in ('count', 'firstRate', 'top3Rate', 'avgPlacement'))
    require(type(count) is int and count > 0 and all(type(x) in (int, float) for x in (first, top, rank))
            and 0 <= first <= top <= 1 and 1 <= rank <= 6, 'API 汇总指标无效')
    require(possible_rank(first, top, rank), 'API 平均名次与六人制登顶率、前三率不相容')
    require(possible_rate(count, first, 2) and possible_rate(count, top, 2),
            'API 登顶率或前三率与样本量不符，无法还原整数人数')
    return [count, float(Decimal(str(first)) * 100), float(Decimal(str(top)) * 100), rank]


def post(endpoint, body):
    request = Request(f'{API}/{endpoint}', data=json.dumps(body).encode(),
                      headers={'Content-Type': 'application/json', 'User-Agent': 'wanxiang-combo-research/1.0'})
    with urlopen(request, timeout=30) as response:
        raw = response.read(4_000_001)
        require(len(raw) <= 4_000_000, 'API 响应过大，已停止')
        result = json.loads(raw)
    require(type(result.get('code')) is int and result['code'] == 1 and result.get('success') is not False
            and isinstance(result.get('data'), dict), f'{endpoint} 请求失败，业务码 {result.get("code")}，已停止')
    return result['data']


def parse_lineups(data, heroes):
    def check_scope(obj):
        require(isinstance(obj, dict) and obj.get('statisticsScope') == 'allPlayers',
                '阵容统计范围必须为全体玩家')
        require(obj.get('groupingMode') == 'rosterSimilarity', '阵容必须按成员相似度分组')

    check_scope(data)
    rows = data.get('lineups')
    require(isinstance(rows, list) and rows, '阵容列表为空或无效')
    names = {str(uid): card['name'] for uid, card in heroes.items()}
    result = []
    for index, row in enumerate(rows[:10], 1):
        check_scope(row)
        require({'count', 'firstRate', 'top3Rate', 'avgPlacement'} <= row.keys(),
                f'阵容 {index} 缺少统计指标')
        members, core = row.get('heroes'), row.get('coreHeroes')
        require(isinstance(members, list) and members, f'阵容 {index} 缺少英雄列表')
        require(isinstance(core, list) and len(core) >= 2, f'阵容 {index} 至少需要两名核心英雄')
        roster = {}
        for member in members:
            uid = member.get('id') if isinstance(member, dict) else None
            require(isinstance(uid, str) and uid in names and member.get('name') == names[uid],
                    f'阵容 {index} 英雄 ID 或名称无效 {uid!r}')
            require(names[uid] not in roster.values(), f'阵容 {index} 英雄重复 {names[uid]}')
            roster[uid] = names[uid]
        leaders = []
        for hero in core:
            uid = hero.get('id') if isinstance(hero, dict) else None
            require(isinstance(uid, str) and uid in roster and hero.get('name', roster[uid]) == roster[uid],
                    f'阵容 {index} 核心英雄 ID 或名称无效 {uid!r}')
            require(roster[uid] not in leaders, f'阵容 {index} 核心英雄重复 {roster[uid]}')
            leaders.append(roster[uid])
        title = f'阵容 {index} {leaders[0]} ＋ {leaders[1]}'
        result.append(dict(name=title, heroes=list(roster.values()), leaders=leaders[:2], metrics=metrics(row)))
    return result


def screen(core, goal, lineups, ids, group):
    base, at, distribution = group(core, None)
    pool = {name for team in lineups if set(core).issubset(team['heroes'])
            for name in team['heroes'] if name not in core}
    partners = []
    for name in sorted(pool):
        row = distribution.get(ids[name])
        if not row or not row['count']:
            continue
        values = metrics(row)
        entry = dict(hero=name, metrics=values)
        level = row.get('avgLevel')
        if level is not None:
            require(type(level) in (int, float) and isfinite(level) and level >= 0, 'API 英雄平均等级无效')
            entry['avg_level'] = level
        partners.append(entry)
    return dict(core=core, goal=goal, base=base, at=at, partners=partners)


def query(tasks, version, heroes, linked=()):
    require(tasks is None or tasks, '查询计划为空，无需发起请求')
    require(tasks is None or len(tasks) <= MAX_TRIALS, '单批最多 10 组对照，请缩小查询计划')
    start = datetime.now(ZONE)
    ids = {h['name']: str(i) for i, h in heroes.items()}
    names = {uid: name for name, uid in ids.items()}
    scope = dict(version=version, time=7)
    board = post('lineups/search', dict(scope, page=1, pageSize=10))
    lineups = parse_lineups(board, heroes)
    lineups_at = datetime.now(ZONE).isoformat()
    contrasts, skipped, cache, screens = [], [], {}, []

    def hero(name):
        return dict(type='hero', id=ids[name], switchVal=True, conditionVal=True)

    def group(included, excluded):
        key = (tuple(sorted(included)), excluded)
        if key not in cache:
            require(len(cache) < 2 * MAX_TRIALS, '已达到单批请求上限')
            sleep(5)
            data = post('explore', dict(scope, page=1, pageSize=1, operator='AND', advancedMode=False,
                                        filters=[hero(n) for n in included],
                                        exclusions=[hero(excluded)] if excluded else []))
            values = metrics(data['base'])
            rows = {}
            for row in data['heroes']:
                uid, count = row['id'], row['count']
                require(isinstance(uid, str) and uid not in rows and type(count) is int
                        and 0 <= count <= values[0], 'API 英雄分布重复或样本数无效')
                if uid in names and 'name' in row:
                    require(row['name'] == names[uid], 'API 英雄分布的 ID 与名称不匹配')
                rows[uid] = row
            require(all(rows.get(ids[n], {}).get('count') == values[0] for n in included)
                    and (not excluded or not rows.get(ids[excluded], {}).get('count')),
                    'API 英雄分布与查询条件不一致')
            cache[key] = values, datetime.now(ZONE).isoformat(), rows
        return cache[key]

    if tasks is None:
        for core, goal in seed_cores(lineups, MAX_TRIALS):
            screens.append(screen(core, goal, lineups, ids, group))
        tasks = choose_partners(screens, linked, MAX_TRIALS)

    for task in tasks:
        core, partner = task['core'], task['partner']
        members = [*core, partner]
        if not any(set(members).issubset(team['heroes']) for team in lineups):
            skipped.append(dict(task, reason='组合未出现在前十阵容'))
            continue
        if screens:
            match = next(s for s in screens if s['core'] == core)
            yes = next(p['metrics'] for p in match['partners'] if p['hero'] == partner)
            yes_at = match['at']
        else:
            yes, yes_at, _ = group(members, None)
        no, no_at, _ = group(core, partner)
        contrasts.append(dict(task, present=yes, absent=no, present_at=yes_at, absent_at=no_at))
    end = datetime.now(ZONE)
    require(start.date() == end.date(), '采集跨日，请重新运行')
    result = dict(version=version, season='S2', mode='万象大赛', segment='顶尖棋手', days=scope['time'],
                  date=end.date().isoformat(), started_at=start.isoformat(), captured_at=end.isoformat(),
                  source=API, lineups_at=lineups_at, lineups=lineups, contrasts=contrasts, skipped=skipped,
                  requests=1 + len(cache))
    if screens:
        result['screens'] = screens
    return result
