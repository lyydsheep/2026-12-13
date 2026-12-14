from html import escape, unescape
import re

from catalog import URLS, require
from facets import extract


KINDS = {'heroCards': '英雄', 'effectCards': '效果牌', 'equipCards': '装备',
         'talentCards': '天赋', 'lords': '棋手'}


def fields(kind, card):
    if kind == 'lords':
        for i, group in enumerate(card.get('talent') or []):
            for j, skill in enumerate(group['cards']):
                yield f'talent[{i}].cards[{j}].desc', group['name'], skill, group.get('level')
        for i, skill in enumerate(card.get('lordCards') or []):
            yield f'lordCards[{i}].desc', '棋手关联卡', skill, None
        return
    yield 'desc', '基础', card, None
    if kind != 'heroCards':
        return
    if card.get('relationName'):
        yield 'relationName', '阵营', {'desc': card['relationName']}, None
    hero = card['heroCard']
    if hero.get('awakeingCard'):
        yield 'heroCard.awakeingCard.desc', '觉醒', hero['awakeingCard'], None
    for i, keyword in enumerate(hero.get('keywordDescription') or []):
        yield f'heroCard.keywordDescription[{i}].desc', '关键词', keyword, None
    for i, skill in enumerate(hero.get('skillList') or []):
        path = f'heroCard.skillList[{i}]'
        yield path + '.desc', '战斗技能', skill, None
        for j, param in enumerate((skill.get('enhanceSkill') or {}).get('params') or []):
            yield f'{path}.enhanceSkill.params[{j}].desc', '强化', param, param['level']


def describe(kind, card):
    entries = []
    for path, role, obj, level in fields(kind, card):
        raw = obj['desc']
        require(isinstance(raw, str), f"{card['name']} {path} 缺少文本")
        text = unescape(re.sub('<[^>]*>', '', raw)).strip()
        parts = extract(text)
        entries.append(dict(path=path, role=role, level=level, name=obj.get('name'),
                            source_id=obj.get('id'), text=text, **parts,
                            unknown=[k for k, v in parts.items() if not v]))
    return {'name': card['name'], 'entries': entries,
            'references': [p['id'] for p in card.get('previewCards') or []]}


def guide(index, version):
    lines = [f'# {version} 机制资料', '',
             '按名称搜索。每条说明保留官方字段位置。摘录用于查找线索，缺项表示未识别或不适用。',
             '基础与觉醒分列。关键词和关联卡只供查阅，不代表主体拥有对应技能。', '']
    for kind, title in KINDS.items():
        items = [(uid, item) for (k, uid), item in index.items() if k == kind]
        lines += [f'## {title}（{len(items)}）', '', f'[官方数据]({URLS[kind]})', '']
        for uid, item in items:
            lines += [f"### {item['name']}（{uid}）", '']
            if not item['entries']:
                lines.append('本批未提供说明。')
            for row in item['entries']:
                heading = row['role']
                if row['level'] is not None:
                    heading += f" · {row['level']}级"
                if row['name'] and row['name'] != item['name']:
                    heading += ' · ' + escape(row['name'])
                quote = escape(' '.join(row['text'].split())) or '原文为空'
                lines.append(f"- **{heading}** {quote} `{row['path']}`")
                if row['role'] == '阵营':
                    continue
                if not row['effects']:
                    lines[-1] += ' （效果待核对）'
                facets = [f"{name} {'、'.join(escape(s) for s in row[key])}"
                          for key, name in [('triggers', '触发'), ('targets', '目标'), ('limits', '限制')]
                          if row[key]]
                if facets:
                    lines.append('  - ' + ' · '.join(facets))
            lines.append('')
    return '\n'.join(lines)
