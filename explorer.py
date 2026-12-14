import base64
import json
from pathlib import Path
import re

from catalog import require
from event_links import event_links
from knowledge import KINDS
from mechanics import LINKS, mechanisms
from public_api import API


def associations(index, cards, tags):
    for a, b, description in LINKS:
        for i, left in tags.items():
            if a not in left:
                continue
            for j, right in tags.items():
                if i == j or b not in right or (a == b and i > j):
                    continue
                note = description
                if a == '灼烧施加':
                    note += ''.join(s for s in mechanisms((i, j), tags) if s.startswith('开战全场焦土'))
                if b == '三分续航':
                    targets = {row['role']: m[1] for row in index['heroCards', j]['entries']
                               if (m := re.search(r'等级最高的(\d+)名【三分】英雄获得[^。]*吸血', row['text']))}
                    if '基础' in targets and '觉醒' in targets:
                        note += f"吸血覆盖等级最高的 {targets['基础']} 名三分英雄，觉醒后覆盖 {targets['觉醒']} 名。"
                yield (('heroCards', i), ('heroCards', j), a + ' · ' + b if a != b else a,
                       note, left[a][0].split('/')[0], right[b][0].split('/')[0], 'related')
    # 直接核对基础效果的目标阵营。只同阵营不构成联动，也不推断会连锁触发。
    for i, left in tags.items():
        if '三分登场' not in left or left['三分登场'][0] != 'desc':
            continue
        for j, right in tags.items():
            if i == j or '三分用牌' in right or '三分续航' in right:
                continue
            source, target = ('heroCards', i), ('heroCards', j)
            if cards[target].get('relationName') == '三分之地':
                note = (f"{index[target]['name']}属于三分之地，已在场时符合{index[source]['name']}登场加级的目标条件。"
                        "这条线索只说明加级范围，不能据此推断连锁登场。")
                yield source, target, '三分登场 · 阵营目标', note, 'desc', 'relationName', 'related'
    yield from event_links(index, cards)


def network(index, cards, tags):
    keys = {key: f'{key[0]}:{key[1]}' for key in index}
    edges = []
    paths = {key: {row['path']: row for row in item['entries']} for key, item in index.items()}
    for left, right, topic, note, src, dst, relation in associations(index, cards, tags):
        require(left != right and src in paths[left] and dst in paths[right], '联动证据不完整')
        if any(row['role'] == '关键词' and row['name'] not in paths[key]['desc']['text'].splitlines()
               for key, row in ((left, paths[left][src]), (right, paths[right][dst]))):
            continue
        edges.append(dict(a=keys[left], b=keys[right], topic=topic, note=note,
                          src=src, dst=dst, directed=relation != 'related', relation=relation))
    return edges


def artwork(folder, url):
    name = (url or '').split('/')[-1]
    if not re.fullmatch(r'[a-f0-9]{32}\.png', name):
        return None
    path = folder / 'art' / name
    if not path.is_file() or path.is_symlink():
        return None
    data = path.read_bytes()
    require(data.startswith(b'\x89PNG\r\n\x1a\n') and len(data) <= 1_000_000, f'无效图片 {name}')
    return 'data:image/png;base64,' + base64.b64encode(data).decode()


def leaderboard(study, rosters, results, candidates):
    if not study or not any(study['boards'].values()):
        return None
    indices = sorted({i for board in study['boards'].values() for i in board})
    entries = {}
    teams = {}
    # 主榜始终读取入榜时的样本。换位表按被排除的英雄取对应方向的复查记录。
    directions = {}
    for result in study['comparisons'] + study.get('review', {}).get('comparisons', []):
        group = frozenset((*result['core'], result['partner']))
        directions.setdefault(group, {})[result['partner']] = result
    for i in indices:
        row = study['comparisons'][i]
        group = frozenset((*row['core'], row['partner']))
        related = list(directions[group].values())
        entries[i] = dict(row, directions=related if len(related) > 1 else [])
        for title in row['lineups']:
            teams[title] = dict(heroes=rosters[title], metrics=vars(results[title]),
                                chains=[chain for c in candidates.values() if title in c['lineups']
                                        for chain in c['chains']])
    view = {k: study[k] for k in ('boards', 'min_gap', 'min_sample', 'scope', 'coverage')}
    # 未入榜方向仅用于搜索反馈和同核心对照，不作为推荐入口。
    other = [{k: r[k] for k in ('core', 'partner', 'present', 'absent', 'delta', 'imbalance', 'count_gap',
                                 'eligible') if k in r}
             for i, r in enumerate(study['comparisons']) if i not in entries]
    return dict(view, entries=entries, teams=teams, other=other, rosters=list(rosters.values()),
                api=study['scope']['source'] == API,
                tested=len(study['comparisons']))


def page(folder, version, index, cards, edges, board=None):
    entries = {}
    for (kind, uid), item in index.items():
        raw = cards[kind, uid]
        entries[f'{kind}:{uid}'] = dict(name=item['name'], kind=KINDS[kind],
            faction=raw.get('relationName'), image=artwork(folder, raw.get('image')),
            thumb=artwork(folder, raw.get('thumb')),
            rows=[{k: row[k] for k in ('role', 'level', 'name', 'text', 'path')} for row in item['entries']])
    data = json.dumps(dict(version=version, cards=entries, edges=edges, board=board), ensure_ascii=False,
                      separators=(',', ':')).replace('<', '\\u003c')
    template = Path(__file__).with_name('explorer.html').read_text(encoding='utf-8')
    for token, file in (('__BOARD_CSS__', 'board.css'), ('__BOARD_JS__', 'board.js')):
        template = template.replace(token, Path(__file__).with_name(file).read_text(encoding='utf-8') if board else '')
    return template.replace('__DATA__', data)
