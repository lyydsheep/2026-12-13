import unittest

import json
from unittest.mock import patch, MagicMock

from public_api import parse_lineups, query

SCOPE = dict(statisticsScope='allPlayers', groupingMode='rosterSimilarity')
CARDS = {1: {'name': '周瑜'}, 2: {'name': '瑶'}, 3: {'name': '吕布'}}
ROW = dict(SCOPE, heroes=[dict(id=str(i), **CARDS[i]) for i in (3, 1, 2)],
           coreHeroes=[{'id': '2'}, {'id': '1'}], recommendedUnits=[{'heroId': '99'}],
           count=100, firstRate=0.25, top3Rate=0.75, avgPlacement=2.5)


class LineupTest(unittest.TestCase):
    def test_top_ten(self):
        rows = [dict(ROW, count=100 - 4 * i) for i in range(12)]
        result = parse_lineups(dict(SCOPE, lineups=rows), CARDS)
        self.assertEqual(result, [
            dict(name=f'阵容 {i} 瑶 ＋ 周瑜', heroes=['吕布', '周瑜', '瑶'], leaders=['瑶', '周瑜'],
                 metrics=[104 - 4 * i, 25, 75, 2.5])
            for i in range(1, 11)])

    def test_scope(self):
        for field in SCOPE:
            for data in (dict(SCOPE, lineups=[ROW], **{field: '错误'}),
                         dict(SCOPE, lineups=[dict(ROW, **{field: '错误'})])):
                with self.subTest(data=data), self.assertRaises(ValueError):
                    parse_lineups(data, CARDS)

    def test_missing_metric(self):
        row = ROW.copy()
        del row['firstRate']
        with self.assertRaisesRegex(ValueError, '指标'):
            parse_lineups(dict(SCOPE, lineups=[row]), CARDS)

    def test_api_rates_require_whole_player_counts_at_two_decimals(self):
        for change in (dict(firstRate=.401), dict(top3Rate=.755)):
            row = dict(ROW, count=1250, firstRate=.4, top3Rate=.76)
            row.update(change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, '整数人数'):
                parse_lineups(dict(SCOPE, lineups=[row]), CARDS)

    def test_invalid_members(self):
        a, b, c = ROW['heroes']
        for change in (dict(heroes=[]), dict(heroes=[a, b, b]), dict(heroes=[dict(a, name='瑶'), b, c]),
                       *(dict(heroes=[dict(a, id=uid), b, c]) for uid in (True, 3.0, '03', '99', [])),
                       dict(coreHeroes=[b]), dict(coreHeroes=[b, b]), dict(coreHeroes=[b, dict(c, name='吕布')]),
                       dict(heroes=[a, b]), dict(coreHeroes=[b, {'id': '99'}])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_lineups(dict(SCOPE, lineups=[dict(ROW, **change)]), CARDS)


class PublicApiTest(unittest.TestCase):
    def setUp(self):
        self.tasks = [dict(core=['周瑜'], partner='瑶'), dict(core=['瑶'], partner='周瑜')]
        self.board = dict(SCOPE, lineups=[ROW])

    @patch('public_api.sleep')
    @patch('public_api.post')
    def test_filters_sample_size_and_reuse(self, request, sleep):
        def respond(endpoint, body):
            self.assertEqual(body['version'], 'v261210')
            self.assertEqual(body['time'], 7)
            if endpoint == 'lineups/search':
                return self.board
            self.assertEqual(endpoint, 'explore')
            self.assertEqual(body['operator'], 'AND')
            heroes = [dict(id=h['id'], count=100) for h in body['filters']]
            return dict(base=ROW, total=25, heroes=heroes, matches=['private'])

        request.side_effect = respond
        batch = query(self.tasks, 'v261210', CARDS)
        self.assertNotIn('private', json.dumps(batch))
        self.assertEqual(batch['contrasts'][0]['present'], [100, 25, 75, 2.5])
        self.assertEqual([([h['id'] for h in c.args[1]['filters']],
                           [h['id'] for h in c.args[1]['exclusions']])
                          for c in request.call_args_list[1:]],
                         [(['1', '2'], []), (['1'], ['2']), (['2'], ['1'])])
        self.assertEqual([c.args for c in sleep.call_args_list], [(5,)] * 3)

    @patch('public_api.sleep')
    @patch('public_api.post')
    def test_ignored_exclusion(self, request, sleep):
        both = dict(base=ROW, heroes=[dict(id=i, count=100) for i in ('1', '2')])
        request.side_effect = [self.board, both, both]
        with self.assertRaisesRegex(ValueError, '查询条件'):
            query(self.tasks, 'v261210', CARDS)

    @patch('public_api.sleep')
    @patch('public_api.post')
    def test_screen_then_query_exclusions(self, request, sleep):
        def respond(endpoint, body):
            if endpoint == 'lineups/search':
                return dict(SCOPE, lineups=[dict(ROW, count=1300)])
            included = [h['id'] for h in body['filters']]
            excluded = [h['id'] for h in body['exclusions']]
            base = (dict(count=800, firstRate=.20, top3Rate=.52, avgPlacement=3) if excluded else
                    dict(count=3300, firstRate=.2767, top3Rate=.6715, avgPlacement=2.5879))
            heroes = [dict(base, id=i) for i in included]
            if not excluded:
                heroes.append(dict(id='3', count=2500, firstRate=.3012, top3Rate=.72,
                                   avgPlacement=2.456, avgLevel=172.1, unrelated='private'))
            return dict(base=base, heroes=heroes, matches=['private'], total=30)

        request.side_effect = respond
        batch = query(None, 'v261210', CARDS)
        self.assertNotIn('private', json.dumps(batch))
        self.assertEqual(batch['screens'][0]['partners'][0]['avg_level'], 172.1)
        self.assertEqual(batch['requests'], 5)
        self.assertEqual(sleep.call_count, 4)
        self.assertEqual([r['core'] for r in batch['contrasts']], [['瑶'], ['瑶', '周瑜']])
        self.assertEqual(batch['contrasts'][0]['present'], [2500, 30.12, 72, 2.456])
        self.assertEqual(batch['contrasts'][0]['absent'], [800, 20, 52, 3])
        self.assertEqual([c.args[1]['exclusions'][0]['id'] for c in request.call_args_list[-2:]], ['3', '3'])

    @patch('public_api.sleep')
    @patch('public_api.post')
    def test_invalid_distribution_stops_capture(self, request, sleep):
        for extra in (dict(id='2', count=10), dict(id='1', count=101), dict(id='3', count=True),
                      dict(id='3', count=10, name='周瑜')):
            request.side_effect = [dict(SCOPE, lineups=[dict(ROW, count=1300)]),
                                   dict(base=ROW, heroes=[dict(id='2', count=100), extra])]
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, '英雄分布'):
                query(None, 'v261210', CARDS)

    @patch('public_api.post')
    def test_empty_plan_and_impossible_ranks_stop_before_explore(self, request):
        with self.assertRaisesRegex(ValueError, '计划为空'):
            query([], 'v261210', CARDS)
        request.assert_not_called()
        request.return_value = dict(SCOPE, lineups=[dict(ROW, firstRate=1, top3Rate=1, avgPlacement=6)])
        with self.assertRaisesRegex(ValueError, '名次'):
            query(self.tasks, 'v261210', CARDS)
        self.assertEqual(request.call_count, 1)

    @patch('public_api.post')
    def test_too_many_requests(self, request):
        with self.assertRaisesRegex(ValueError, '最多 10'):
            query(self.tasks * 6, 'v261210', CARDS)
        request.assert_not_called()

    @patch('public_api.urlopen')
    def test_throttled(self, request):
        response = MagicMock()
        response.read.return_value = b'{"code":42000}'
        request.return_value.__enter__.return_value = response
        with self.assertRaisesRegex(ValueError, '42000'):
            query(self.tasks, 'v261210', CARDS)
        self.assertEqual(request.call_count, 1)
