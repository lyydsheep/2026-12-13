import json
from pathlib import Path
import unittest

from research import (choose_partners, connect, followup_plans, missing_hands, partner_summary, rank_trials,
                      screening_table, seed_cores)
from updates import next_plan
from wxq import Metrics


class SelectionTest(unittest.TestCase):
    def test_distinct_cores_and_two_goals(self):
        def team(a, b, n, first, top3):
            return dict(leaders=[a, b], heroes=[a, b, '补位'], metrics=[n, first, top3, 3])

        teams = [team('甲', '乙', 700, 35, 55), team('丙', '丁', 900, 29, 82),
                 team('甲', '戊', 1200, 27, 70), team('己', '庚', 40, 98, 99)]
        self.assertEqual(list(seed_cores(teams, 10)), [(['甲'], 'first'), (['甲', '乙'], 'first'),
                         (['丙'], 'top3'), (['丙', '丁'], 'top3'), (['甲', '戊'], 'top3')])
        self.assertEqual(len(list(seed_cores(teams, 3))), 3)

    def test_round_robin_and_partner_evidence_only(self):
        def partner(hero, count, first, top3):
            return dict(hero=hero, metrics=[count, first, top3, 3])

        partners = [partner('名次高', 800, 50, 62), partner('稳定', 800, 43, 88),
                    partner('相关', 900, 35, 65), partner('太少', 499, 95, 99),
                    partner('几乎必带', 1600, 95, 99)]
        first = dict(core=['甲', '乙'], goal='first', base=[2000, 20, 50, 3], partners=partners)
        second = dict(first, core=['丙'], goal='top3')
        links = {frozenset(('乙', '相关')), frozenset(('甲', '乙'))}
        tasks = choose_partners([first, second], links, 4)
        self.assertEqual([t['partner'] for t in tasks], ['相关', '稳定', '名次高', '相关'])
        self.assertEqual(choose_partners([dict(first, partners=[])], links, 10), [])
        stats = dict(screens=[first, second], version='test', contrasts=tasks)
        self.assertEqual(next_plan(stats, {})['contrasts'], [
            dict(core=['甲', '乙'], partner='稳定'), dict(core=['丙'], partner='名次高')])

    def test_pending_plan_uses_same_screen_for_priority_only(self):
        screen = dict(core=['甲'], goal='first', base=[2000, 30, 55, 3], partners=[
            dict(hero='一次', metrics=[600, 37, 70, 3]),
            dict(hero='二次', metrics=[1500, 34, 70, 3]),
            dict(hero='仅前三', metrics=[500, 31, 70, 3]),
            dict(hero='差距小', metrics=[500, 31, 56, 3]),
            dict(hero='必带', metrics=[2000, 30, 55, 3]),
        ])
        stats = dict(version='test', screens=[screen], contrasts=[])
        plan = next_plan(stats, {})
        self.assertEqual([r['partner'] for r in plan['contrasts']], ['二次', '一次', '仅前三'])
        self.assertTrue(all(set(t) == {'core', 'partner'} for t in plan['contrasts']))
        report = '\n'.join(screening_table(stats, plan))
        self.assertIn('差距小 | 500 | 31.00% | 56.00% | 3.00 | 初筛未达门槛', report)
        self.assertIn('必带 | 2000 | 30.00% | 55.00% | 3.00 | 样本待补', report)
        self.assertEqual(report.count('下轮计划'), 3)
        stats['contrasts'] = plan['contrasts']
        self.assertFalse(next_plan(stats, {})['contrasts'])


class ConnectionTest(unittest.TestCase):
    def test_same_event_chains_and_partial_evidence(self):
        def edge(a, b, topic='登场', relation='responds'):
            return dict(a=f'heroCards:{a}', b=f'heroCards:{b}', topic=topic, relation=relation)

        edges = [edge(1, 2, relation='activates'), edge(2, 3), edge(2, 4, '整备'), edge(2, 5, relation='related'),
                 edge(6, 2), dict(edge(2, 7), b='effectCards:7'), edge(2, 8, relation='activates')]
        candidates = {(1, 2, n): {} for n in range(3, 9)}
        connect(candidates, edges)
        self.assertEqual(candidates[1, 2, 3]['chains'], [[0, 1]])
        for n in (4, 5, 6, 8):
            self.assertEqual(candidates[1, 2, n]['chains'], [])
            self.assertEqual(candidates[1, 2, n]['coverage'], 'full')
        self.assertEqual(candidates[1, 2, 7]['links'], [0])
        self.assertEqual(candidates[1, 2, 7]['coverage'], 'partial')


class RankingTest(unittest.TestCase):
    def setUp(self):
        self.stats = json.loads(Path('example/stats.json').read_bytes())
        self.stats['contrasts'] = []
        self.candidates, self.trials = {}, {}

    def add(self, core, partner, yes, no):
        group = tuple(sorted((*core, partner)))
        self.candidates[group] = dict(heroes=list(map(str, group)), lineups=['甲'], links=[], coverage='none', chains=[])
        self.stats['contrasts'].append(dict(core=list(map(str, core)), partner=str(partner)))
        self.trials[core, partner] = (Metrics(*yes), Metrics(*no))

    def test_per_goal_sample_gates_and_unrounded_difference(self):
        self.add((1,), 2, (500, 25.01, 63, 3), (501, 20.01, 60, 3.1))
        self.add((1,), 3, (500, 28, 85, 2.1), (500, 31, 56, 3))
        self.add((1,), 4, (499, 45, 90, 2), (500, 10, 50, 3))
        self.add((1,), 5, (500, 15, 45, 4), (700, 9, 35, 4.7))
        self.add((1,), 6, (600, 36, 74, 2.5), (500, 15, 55, 3))
        study = rank_trials(self.stats, self.candidates, self.trials, False)
        self.assertEqual(study['boards'], {'first': [4, 0], 'top3': [1, 4]})
        self.assertEqual(study['comparisons'][0]['delta']['first'], 5)
        local = rank_trials(self.stats, self.candidates, self.trials, True)
        self.assertEqual(local['boards'], {'first': [], 'top3': []})

    def test_partner_summary_separates_absolute_rate_difference_and_popularity(self):
        self.add((1,), 2, (3500, 35, 78, 2.1), (500, 25, 66, 3))
        self.add((1,), 3, (1500, 30, 70, 3), (2500, 10, 52, 3))
        self.add((1,), 4, (3000, 25, 60, 3), (1000, 24, 61, 3))
        self.add((1,), 5, (499, 90, 95, 1.25), (3501, 12, 45, 4))
        study = rank_trials(self.stats, self.candidates, self.trials, False)
        for row in study['comparisons']:
            row.update(core_count=4000, count_gap=0)
        heroes = {i: dict(name=name) for i, name in enumerate('甲乙丙丁戊', 1)}
        report = '\n'.join(partner_summary(study, heroes))
        self.assertIn('| 甲 | 4 | 乙 35.00% † | 丙 +20.00 | 乙 78.00% † | 丙 +18.00 |', report)
        self.assertIn('丁出现在 3000/4000 条终局中（75.0%）', report)
        self.assertNotIn('戊', report)
        study['comparisons'][2]['count_gap'] = 10
        self.assertNotIn('丁出现在', '\n'.join(partner_summary(study, heroes)))

    def test_one_rank_per_combo_two_directions(self):
        self.add((1, 2), 3, (1500, 40, 75, 2.1), (2000, 15, 50, 3))
        self.add((1, 3), 2, (1500, 40, 75, 2.1), (1800, 21, 60, 3))
        study = rank_trials(self.stats, self.candidates, self.trials, False)
        self.assertEqual(study['boards'], {'first': [0], 'top3': [0]})
        self.assertEqual(len(study['comparisons']), 2)
        self.assertEqual(followup_plans(self.stats, study, 10)[0]['contrasts'], self.stats['contrasts'])
        reordered = dict(reversed(list(self.trials.items())))
        self.assertEqual(study, rank_trials(self.stats, self.candidates, reordered, False))

    def test_missing_hands_skip_repeated_and_unranked_groups(self):
        self.add((1,), 2, (1000, 40, 75, 2.1), (1000, 15, 50, 3))
        self.add((1,), 3, (1000, 20, 50, 3), (1000, 19, 49, 3))
        self.add((1, 2), 3, (1000, 40, 75, 2.1), (1000, 15, 50, 3))
        self.add((1, 3), 2, (1000, 40, 75, 2.1), (1000, 20, 52, 3))
        study = rank_trials(self.stats, self.candidates, self.trials, False)
        heroes = {1: {'name': '甲'}, 2: {'name': '乙'}, 3: {'name': '丙'}}
        self.assertEqual(missing_hands(study, heroes), [
            dict(core=['乙'], partner='甲'), dict(core=['乙', '丙'], partner='甲')])
        study['review'] = dict(comparisons=[dict(core=[2], partner=1), dict(core=[3, 2], partner=1)])
        self.assertEqual(missing_hands(study, heroes), [])
