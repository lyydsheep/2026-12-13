import re
from collections import defaultdict
from datetime import date


def _date(value, field):
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        except ValueError:
            pass
    raise ValueError(f'{field} 必须是 YYYY-MM-DD 格式的有效日期')


def _label(value):
    return (isinstance(value, str) and value and value.strip() == value
            and not re.search(r'[\x00-\x1f<>|]', value))


def _metrics(ranks):
    n = len(ranks)
    return [n, round(100 * ranks.count(1) / n, 1),
            round(100 * sum(r <= 3 for r in ranks) / n, 1), round(sum(ranks) / n, 2)]


def aggregate(data, plan):
    """汇总截至指定日期（含当天）的终局。调用方负责官方英雄映射和对照计划校验。"""
    if not isinstance(data, dict):
        raise ValueError('终局数据必须是对象')
    for field in ('version', 'season', 'segment'):
        if not _label(data.get(field)):
            raise ValueError(f'缺少或无效的统计字段 {field}')
    if data.get('mode') != '万象大赛':
        raise ValueError('只支持万象大赛')
    end = _date(data.get('date'), '统计截止日期')
    days = data.get('days')
    if type(days) is not int or not 1 <= days <= end.toordinal():
        raise ValueError('统计窗口 days 必须是正整数且不能超出日期范围')
    matches = data.get('matches')
    if not isinstance(matches, list) or not matches:
        raise ValueError('终局记录 matches 必须是非空数组')

    seen = set()
    groups = defaultdict(list)
    for i, row in enumerate(matches, 1):
        if not isinstance(row, dict):
            raise ValueError(f'第 {i} 条终局记录必须是对象')
        uid = row.get('id')
        if not isinstance(uid, str) or not uid.strip() or uid != uid.strip():
            raise ValueError(f'第 {i} 条终局记录的 id 无效')
        if uid in seen:
            raise ValueError(f'第 {i} 条终局记录的 id 重复')
        seen.add(uid)
        played = _date(row.get('date'), f'第 {i} 条终局日期')
        if not 0 <= (end - played).days < days:
            raise ValueError(f'第 {i} 条终局日期超出统计窗口')
        rank = row.get('placement')
        if type(rank) is not int or not 1 <= rank <= 6:
            raise ValueError(f'第 {i} 条终局名次必须是 1 到 6 的整数')
        heroes = row.get('heroes')
        if not isinstance(heroes, list) or not heroes or not all(map(_label, heroes)):
            raise ValueError(f'第 {i} 条终局英雄列表无效')
        if len(set(heroes)) != len(heroes):
            raise ValueError(f'第 {i} 条终局英雄重复')
        groups[tuple(sorted(heroes))].append(rank)
    if all(rank == 1 for ranks in groups.values() for rank in ranks):
        raise ValueError('不能仅使用第一名样本')

    top = sorted(groups, key=lambda team: (-len(groups[team]), team))[:10]
    lineups = [{'name': ' ＋ '.join(team), 'heroes': list(team), 'metrics': _metrics(groups[team])}
               for team in top]
    contrasts, skipped = [], []
    for item in plan:
        core, partner = set(item['core']), item['partner']
        present, absent = [], []
        for team, ranks in groups.items():
            if core.issubset(team):
                (present if partner in team else absent).extend(ranks)
        if not present or not absent:
            skipped.append({**item, 'reason': '包含组或排除组缺少样本'})
        elif not any(core.issubset(team) and partner in team for team in top):
            skipped.append({**item, 'reason': '前十阵容中没有该组合'})
        else:
            contrasts.append({**item, 'present': _metrics(present), 'absent': _metrics(absent)})

    stats = {k: data[k] for k in ('version', 'season', 'date', 'mode', 'segment', 'days')}
    return dict(stats, source='local:matches', lineups=lineups, contrasts=contrasts, skipped=skipped)
