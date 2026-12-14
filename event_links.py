"""从基础卡面和明确监听友军事件的被动技能推导搭档，不推断实战成功率。"""
import re
from collections import defaultdict


_EVENT = r'(?:登场|整备|开团|牺牲)'
_OWNS = re.compile(rf'^\s*({_EVENT})：(?=\S)', re.M)
_ALLY_TRIGGER = re.compile(rf'^被动：(友军触发({_EVENT})时，[^。\n]+)。', re.M)
_LISTENS = re.compile(
    rf'(?:^|。)(?:本回合)?(?:每当)?(?:你的英雄|你的单位|你)每?触发(?:过)?(?:\d+次)?'
    rf'({_EVENT}(?:或{_EVENT})?)效果(?:时)?[，：]|^触发(开团)时，', re.M)
_RANDOM = re.compile(
    rf'^({_EVENT})：(?:[^。\n]+，并且)?随机触发(\d+)名(?:【([^】]+)】)?英雄的({_EVENT})效果。$', re.M)
_TARGET = re.compile(rf'指定1名英雄，触发其({_EVENT})效果。')
_ALL = re.compile(rf'立即触发所有英雄的({_EVENT})效果。')
_RELATION = {'三分': '三分之地', '大河': '大河流域'}


def _direct(kind, text):
    if kind == 'effectCards':
        if match := _TARGET.fullmatch(text):
            yield match[1], None, '指定{target}时可触发其'
        elif match := _ALL.fullmatch(text):
            yield match[1], None, '立即触发所有英雄（含{target}）的'
    elif kind == 'heroCards':
        for phase, count, faction, event in _RANDOM.findall(text):
            tag = f'【{faction}】' if faction else ''
            yield event, faction, (f'{phase}时随机触发{count}名{tag}英雄的'
                                   + event + '效果，选中{target}才会触发其')


def event_links(index, cards):
    """生成 (来源, 搭档, 事件, 条件说明, 来源路径, 搭档路径, 触发关系)。"""
    owners = defaultdict(dict)
    listeners = defaultdict(dict)
    direct = defaultdict(dict)
    for key, item in index.items():
        kind = key[0]
        if kind not in ('heroCards', 'effectCards', 'talentCards'):
            continue
        for entry in item['entries']:
            if kind == 'heroCards' and entry['role'] == '战斗技能':
                for clause, event in _ALLY_TRIGGER.findall(entry['text']):
                    listeners[event].setdefault(key, (entry['path'], clause))
            if entry['path'] != 'desc' or entry['role'] != '基础':
                continue
            text = entry['text']
            if kind == 'heroCards':
                for event in _OWNS.findall(text):
                    owners[event][key] = entry['path']
            if kind != 'effectCards':
                for events, opening in _LISTENS.findall(text):
                    for event in (events or opening).split('或'):
                        clause = text.replace('\n', '，').rstrip('。').replace('。', '，')
                        listeners[event][key] = entry['path'], clause
            for event, faction, action in _direct(kind, text):
                direct[event][key] = entry['path'], faction, action

    seen = set()
    for event, heroes in owners.items():
        for hero, path in heroes.items():
            name = index[hero]['name']
            for other, (dest, clause) in listeners[event].items():
                link = hero, other, event
                if hero == other or link in seen:
                    continue
                seen.add(link)
                note = f'{name}触发{event}可计入{index[other]["name"]}的条件（{clause}）。'
                yield hero, other, event, note, path, dest, 'responds'
            for source, (origin, faction, action) in direct[event].items():
                link = source, hero, event
                if source == hero or link in seen:
                    continue
                if faction and cards.get(hero, {}).get('relationName') != _RELATION.get(faction, faction):
                    continue
                seen.add(link)
                note = f'{index[source]["name"]}{action.format(target=name)}{event}效果。'
                yield source, hero, event, note, origin, path, 'activates'
