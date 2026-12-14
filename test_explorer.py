import json
from pathlib import Path
import unittest

from catalog import load_catalog
from explorer import network, page
from knowledge import describe
from mechanics import matched_evidence


class ExplorerTest(unittest.TestCase):
    def setUp(self):
        names = ['曹操', '貂蝉', '马可波罗', '小乔', '大乔', '唤醒', '登场人物']
        desc = ['整备：随机触发1名【三分】英雄的登场效果。', '登场：【三分】英雄等级+1。',
                '登场：自身及阿科米亚核心等级+3。', '每当你的英雄触发登场效果时，随机3名英雄等级+1。',
                '你的英雄每触发2次登场效果，大乔的法力值上限永久-5且等级+1。',
                '指定1名英雄，触发其登场效果。', '获得2张具有登场效果的英雄牌。']
        self.cards = {('heroCards' if i < 5 else 'effectCards', i):
                      dict(name=name, desc=desc[i], heroCard={}, relationName='日落海' if i == 2 else '三分之地')
                      for i, name in enumerate(names)}

    def links(self):
        index = {k: describe(k[0], c) for k, c in self.cards.items()}
        return network(index, self.cards, {})

    def test_direction_and_faction(self):
        edges = self.links()
        notes = {(e['a'], e['b']): e['note'] for e in edges}
        self.assertEqual(len(notes), len(edges))
        self.assertEqual(len(edges), 7)
        self.assertIn('随机', notes['heroCards:0', 'heroCards:1'])
        self.assertIn('2次', notes['heroCards:1', 'heroCards:4'])
        self.assertIn('指定', notes['effectCards:5', 'heroCards:2'])
        relations = {(e['a'], e['b']): e['relation'] for e in edges}
        self.assertEqual(relations['heroCards:0', 'heroCards:1'], 'activates')
        self.assertEqual(relations['heroCards:1', 'heroCards:4'], 'responds')
        self.assertNotIn(('heroCards:0', 'heroCards:2'), notes)
        self.assertFalse(any('effectCards:6' in pair for pair in notes))
        del self.cards['heroCards', 1]['relationName']
        self.assertEqual(len(self.links()), 6)

    def test_keyword_and_awakened_event_do_not_grant_base_event(self):
        hero = self.cards['heroCards', 1]
        hero['heroCard'] = dict(keywordDescription=[dict(desc=hero['desc'])], awakeingCard=dict(desc=hero['desc']))
        hero['desc'] = '获得1张登场英雄牌。'
        self.assertFalse(any('heroCards:1' in (e['a'], e['b']) for e in self.links()))

    def test_only_a_confirmed_faction_can_receive_the_entry_bonus(self):
        index = {k: describe(k[0], c) for k, c in self.cards.items()}
        tags = {uid: matched_evidence(row['entries']) for (kind, uid), row in index.items() if kind == 'heroCards'}
        edges = [e for e in network(index, self.cards, tags) if e['dst'] == 'relationName']
        self.assertEqual({e['b'] for e in edges}, {'heroCards:0', 'heroCards:3', 'heroCards:4'})
        self.assertTrue(all(e['a'] == 'heroCards:1' and e['src'] == 'desc' and not e['directed'] for e in edges))
        self.assertEqual(next(r['text'] for r in index['heroCards', 3]['entries']
                              if r['path'] == 'relationName'), '三分之地')

    def test_ally_passive_has_a_distinct_source_from_death_or_awakened_effects(self):
        self.cards['heroCards', 0]['desc'] = '牺牲：获得1张古币。'
        skill = dict(desc='被动：友军触发牺牲时，获得1层狂暴之力。主动：造成物理伤害。')
        self.cards['heroCards', 1].update(desc='拥有牺牲的英雄阵亡时，临时等级+10。',
                                          heroCard=dict(skillList=[skill]))
        self.cards['heroCards', 2].update(heroCard=dict(awakeingCard=skill))
        edges = [e for e in self.links() if e['topic'] == '牺牲']
        self.assertEqual(len(edges), 1)
        self.assertEqual((edges[0]['a'], edges[0]['b'], edges[0]['relation'], edges[0]['dst']),
                         ('heroCards:0', 'heroCards:1', 'responds', 'heroCard.skillList[0].desc'))
        self.assertNotIn('主动', edges[0]['note'])

    def test_sacrifice_death_and_shared_conditions_are_not_trigger_chains(self):
        desc = ['复生\n牺牲：获得1张古币。', '每当你拥有牺牲效果的英雄阵亡时，李信临时等级+10。',
                '指定1名英雄，触发其牺牲效果。', '对武则天使用古币时，穿戴装备最多的1名其他英雄等级+2。']
        cards = {('heroCards', i): dict(name=str(i), desc=text, heroCard={}) for i, text in enumerate(desc)}
        index = {key: describe(key[0], card) for key, card in cards.items()}
        tags = {uid: matched_evidence(row['entries']) for (_, uid), row in index.items()}
        edges = network(index, cards, tags)
        self.assertEqual({(e['a'], e['b']) for e in edges},
                         {('heroCards:0', 'heroCards:1'), ('heroCards:0', 'heroCards:3')})
        self.assertFalse(any(e['directed'] for e in edges))
        self.assertTrue(all(e['relation'] == 'related' for e in edges))

    def test_offline_page_and_escaping(self):
        folder = Path('example')
        _, _, cards, _ = load_catalog(folder)
        index = {k: describe(k[0], c) for k, c in cards.items()}
        tags = {i: matched_evidence(item['entries']) for (kind, i), item in index.items() if kind == 'heroCards'}
        edges = network(index, cards, tags)
        self.assertTrue(any(e['a'] == 'heroCards:1241' and '100级' in e['note'] for e in edges))
        name = '</script><img src=x>'
        index['heroCards', 1241]['name'] = name
        html = page(folder, 'test', index, cards, edges)
        self.assertNotIn(name, html)
        data = json.loads(html.split('id="data">')[1].split('</script>')[0])
        self.assertEqual(data['edges'], edges)
        self.assertEqual(data['cards']['heroCards:1241']['name'], name)
