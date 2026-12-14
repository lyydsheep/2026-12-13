from collections import defaultdict
from itertools import combinations
import re


RULES = {
    '灼烧施加': r'每秒被施加一次灼烧',
    '异常成长': r'每施加[^。]*灼烧[^。]*等级永久',
    '三分登场': r'登场：【三分】英雄等级',
    '三分用牌': r'使用【三分】英雄牌时[^。]*等级',
    '三分续航': r'【三分】英雄获得[^。]*吸血',
    '全体登场成长': r'登场：全体英雄等级\+',
    '觉醒攻速': r'每有1名已觉醒英雄，攻击速度',
    '觉醒加级': r'其他已觉醒英雄等级',
    '神性吸收': r'非神性【建木】英雄[^。]*。战斗开始时吸收',
    '全场焦土': r'战斗开始时将整个战场化为焦土',
    '召唤图腾': r'在场时，召唤[^。]*图腾。',
    '图腾成长': r'开团：场上每有1个图腾，[^。]*等级\+',
    '牺牲英雄': r'(?:^|\n)牺牲：',
    '邻位赋予牺牲': r'自身及左右\d+格的英雄获得牺牲：',
    '阵亡成长': r'拥有牺牲效果的英雄阵亡时，[^。]*临时等级\+',
    '整备用币': r'整备：[^。]*使用1张古币。',
    '获得古币': r'获得1张古币',
    '古币转级': r'对[^。，]+使用古币时，穿戴装备最多的1名其他英雄等级',
    '古币复生': r'本回合每使用\d+张古币牌，获得\d+次复生',
    '古币加级': r'古币牌会额外提供\d+临时等级',
}
LINKS = [
    ('灼烧施加', '异常成长', '灼烧计次与永久成长。核对同秒多目标计数和焦土覆盖时间。'),
    ('三分登场', '三分用牌', '使用三分牌与登场成长。单独重触发登场能否算用牌仍待验证。'),
    ('三分登场', '三分续航', '三分英雄同幅加级，不改变彼此的等级顺序。开团时先核对主力是否排进吸血目标。'),
    ('三分用牌', '三分续航', '用牌补等级照顾的是低等级队友，开团吸血优先给高等级队友。两次选中的英雄可能不同。'),
    ('全体登场成长', '三分续航', '登场给全体加级，开团吸血只覆盖高等级三分英雄。全体同幅加级不会直接改变等级顺序。'),
    ('觉醒攻速', '觉醒加级', '两张牌共享觉醒条件。攻速看场上已觉醒人数，想拿到搭档给的等级，主力要先觉醒。两者没有互相触发的证据。'),
    ('神性吸收', '神性吸收', '两名神性英雄均需邻接非神性建木目标。检查是否争抢同一目标。'),
    ('召唤图腾', '图腾成长', '图腾在场时才计入开团成长。除自身外，受益队友是随机选的。'),
    ('牺牲英雄', '阵亡成长', '拥有牺牲效果的英雄阵亡时可提供临时等级。单独触发牺牲能否计作阵亡仍待验证。'),
    ('邻位赋予牺牲', '阵亡成长', '把希望获得牺牲效果的英雄放在赋予者左右相邻格。仍需验证临时获得牺牲的英雄阵亡时，是否计入成长条件。'),
    ('整备用币', '古币复生', '整备会使用古币。自动用牌能否计入本回合复生所需次数仍待验证。'),
    ('整备用币', '古币加级', '整备提供古币使用机会。额外等级为临时收益，需核对古币实际目标。'),
    ('获得古币', '古币转级', '拿到古币后要对转级英雄使用，等级才会给装备最多的另一名英雄。先核对装备分配和实际用牌目标。'),
]


def matched_evidence(entries):
    found = {}
    for entry in entries:
        if entry['role'] not in ('基础', '关键词', '战斗技能', '强化'):
            continue
        text, path = entry['text'], entry['path']
        if entry['level'] is not None:
            path = f"{path}/{entry['level']}级"
        for tag, pattern in RULES.items():
            if re.search(pattern, text):
                found.setdefault(tag, (path, text))
    return found


def mechanisms(ids, tags):
    notes = []
    for a, b, description in LINKS:
        if any(a in tags[i] and b in tags[j] for i in ids for j in ids if i != j):
            notes.append(description)
            if a == '灼烧施加':
                for i in ids:
                    if '全场焦土' in tags[i] and a in tags[i]:
                        path = tags[i]['全场焦土'][0]
                        notes.append(f'开战全场焦土节点为{path.split("/")[-1]}。')
    return notes


def discover(rosters, heroes, tags):
    sources = defaultdict(list)
    for lineup, ids in rosters.items():
        for size in (2, 3):
            for group in combinations(sorted(ids), size):
                sources[group].append(lineup)
    return {ids: {'heroes': [heroes[i]['name'] for i in ids], 'lineups': names,
                  'mechanisms': mechanisms(ids, tags)} for ids, names in sources.items()}
