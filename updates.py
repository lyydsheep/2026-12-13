import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import subprocess

from catalog import digest, require
from matches import aggregate
from public_api import MAX_TRIALS, query
from research import pending_partners

EXPLORER = 'https://www.datawxq.com/explorer'
LOCAL = 'local:matches'


def validate_directions(data, known):
    seen = set()
    for field in ('contrasts', 'skipped'):
        rows = data.get(field, [] if field == 'skipped' else None)
        require(isinstance(rows, list), f'{field} 必须是数组')
        for i, row in enumerate(rows, 1):
            where = f'{field} 第 {i} 行'
            require(isinstance(row, dict), f'{where} 必须是对象')
            core, partner = row.get('core'), row.get('partner')
            require(isinstance(core, list) and len(core) in (1, 2), f'{where} 核心须有一或两名英雄')
            for hero in [*core, partner]:
                require(isinstance(hero, str) and hero in known, f'{where} 未知英雄 {hero!r}')
            key = (frozenset(core), partner)
            require(len(set(core)) == len(core) and partner not in core and key not in seen,
                    f'{where} 有重复英雄或重复查询')
            seen.add(key)


def tasks_for(rows):
    return [{'core': row['core'], 'partner': row['partner']} for row in rows]


def next_plan(stats, candidates):
    if stats.get('screens'):
        return {'version': stats['version'], 'contrasts': pending_partners(stats, MAX_TRIALS)}
    tasks = tasks_for(stats['contrasts'] + stats.get('skipped', []))
    covered = {frozenset([*row['core'], row['partner']]) for row in tasks}
    anchors = {hero for task in tasks for hero in task['core']}
    for item in candidates.values():
        if len(tasks) >= MAX_TRIALS and stats['source'] != LOCAL:
            break
        pair = item['heroes']
        if len(pair) != 2 or not item['mechanisms'] or frozenset(pair) in covered:
            continue
        roster = next(t['heroes'] for t in stats['lineups'] if t['name'] == item['lineups'][0])
        first, second = sorted(pair, key=lambda hero: (hero not in anchors, roster.index(hero)))
        tasks.append({'core': [first], 'partner': second})
    return {'version': stats['version'], 'contrasts': tasks}


def read_plan(path, version, known):
    try:
        data = json.loads(path.read_bytes())
        require(isinstance(data, dict) and data.get('version') == version, '查询计划与卡牌版本不一致')
        validate_directions(data, known)
    except ValueError as error:
        raise ValueError(f'{path} {error}') from error
    return tasks_for(data['contrasts'])


def browser_stats(tasks, version):
    require(len(tasks) <= 10, '单批最多 10 组对照，请缩小查询计划')
    script = Path(__file__).with_name('dom.js').read_text(encoding='utf-8')
    script += '''
const space = await taskSpace('万象棋授权统计采集');
try {
  const stats = await capture(space.page('p1'), %s, %s);
  console.log('WXQ_RESULT ' + JSON.stringify(stats));
} finally {
  await space.finish({keep: []});
}
''' % (json.dumps(tasks), json.dumps(version))
    zone = timezone(timedelta(hours=8))
    start = datetime.now(zone)
    try:
        run = subprocess.run(['ego-browser', 'nodejs'], input=script, text=True,
                             capture_output=True, timeout=480)
    except subprocess.TimeoutExpired as error:
        raise ValueError('浏览器采集超时，未写入快照') from error
    require(run.returncode == 0, f'浏览器采集失败 {run.stderr[-600:]}')
    payloads = [s.removeprefix('WXQ_RESULT ') for s in run.stdout.splitlines()
                if s.startswith('WXQ_RESULT ')]
    require(len(payloads) == 1, '未收到唯一的完整浏览器结果')
    result = json.loads(payloads[0])
    received = result['contrasts'] + result['skipped']
    require(sorted((r['core'], r['partner']) for r in received) ==
            sorted((r['core'], r['partner']) for r in tasks), '浏览器返回的查询与计划不一致')
    end = datetime.now(zone)
    require(start.date() == end.date(), '采集跨日，请重新运行')
    result.update(version=version, date=end.date().isoformat(), source=EXPLORER,
                  captured_at=end.isoformat(), started_at=start.isoformat())
    return result


def collect(args, manifest, heroes, edges):
    version = manifest['version']
    known = {hero['name'] for hero in heroes.values()}
    require(len(known) == len(heroes), '当前目录存在同名英雄，不能按名称采集')
    require(args.plan is not None or args.datawxq_api, '只有公开 API 支持省略计划自动选题')
    tasks = read_plan(args.plan, version, known) if args.plan is not None else None
    if args.datawxq_api:
        names = {f'heroCards:{uid}': h['name'] for uid, h in heroes.items()}
        linked = {frozenset((names[e['a']], names[e['b']])) for e in edges
                  if e['a'] in names and e['b'] in names}
        return query(tasks, version, heroes, linked)
    if args.authorized_datawxq:
        return browser_stats(tasks, version)
    raw = args.matches.read_bytes()
    data = json.loads(raw)
    require(data['version'] == version, '战绩和卡牌版本不一致')
    result = aggregate(data, tasks)
    for match in data['matches']:
        for hero in match['heroes']:
            require(hero in known, f'战绩中有未知英雄 {hero}')
    result['input_sha256'] = digest(raw)
    return result
