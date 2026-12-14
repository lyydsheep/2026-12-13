import unittest

from matches import aggregate


META = dict(version='v261210', season='S2', date='2026-12-13', mode='万象大赛',
            segment='顶尖棋手', days=7)


def sample(*rows):
    return dict(META, matches=[dict(id=str(i), date=META['date'], placement=rank, heroes=team)
                               for i, (rank, team) in enumerate(rows)])


class MatchesTest(unittest.TestCase):
    def test_snapshot(self):
        data = sample((1, ['瑶', '周瑜']), (3, ['周瑜', '瑶']), (4, ['瑶', '周瑜']),
                      (6, ['周瑜', '吕布']))
        data['matches'][0]['date'] = '2026-12-07'
        pair = dict(core=['周瑜'], partner='瑶')
        stats = aggregate(data, [pair])
        self.assertEqual(stats, dict(META, source='local:matches', skipped=[], lineups=[
            dict(name='周瑜 ＋ 瑶', heroes=['周瑜', '瑶'], metrics=[3, 33.3, 66.7, 2.67]),
            dict(name='吕布 ＋ 周瑜', heroes=['吕布', '周瑜'], metrics=[1, 0, 0, 6])],
            contrasts=[dict(pair, present=[3, 33.3, 66.7, 2.67], absent=[1, 0, 0, 6])]))

    def test_top_ten_limits_candidates_but_not_samples(self):
        trio = dict(core=['蔡文姬', '貂蝉'], partner='吕布')
        rare = dict(core=['貂蝉'], partner='曹操')
        rows = [(1, ['貂蝉', '蔡文姬', '吕布'])] * 2
        rows += [(2, ['周瑜', hero]) for hero in
                 ('瑶', '甄姬', '貂蝉', '吕布', '女娲', '盘古', '妲己', '王昭君', '曹操')] * 2
        rows += [(4, ['貂蝉', '吕布', '蔡文姬', '曹操']), (6, ['貂蝉', '蔡文姬'])]
        plan = [rare, trio]
        stats = aggregate(sample(*rows), plan)
        self.assertEqual(aggregate(sample(*reversed(rows)), plan), stats)
        self.assertEqual(len(stats['lineups']), 10)
        self.assertTrue(all(t['metrics'][0] == 2 for t in stats['lineups']))
        self.assertEqual(stats['contrasts'], [dict(trio, present=[3, 66.7, 66.7, 2],
                                                   absent=[1, 0, 0, 6])])
        self.assertEqual(len(stats['skipped']), 1)
        self.assertEqual(stats['skipped'][0]['partner'], '曹操')
        self.assertIn('前十', stats['skipped'][0]['reason'])

    def test_missing_group(self):
        data = sample((2, ['瑶', '周瑜']))
        plan = [dict(core=['周瑜'], partner=name) for name in ('瑶', '吕布')]
        stats = aggregate(data, plan)
        self.assertEqual(stats['contrasts'], [])
        self.assertEqual([s['partner'] for s in stats['skipped']], ['瑶', '吕布'])
        self.assertTrue(all(s['reason'] for s in stats['skipped']))

    def test_invalid_batch(self):
        data = sample((2, ['周瑜', '瑶']))
        for bad in (None, {}, sample(), sample((1, ['瑶']), (1, ['周瑜'])),
                    dict(data, matches=[None]), dict(data, matches={}), dict(data, mode='排位'),
                    dict(data, version=' '), dict(data, segment='a|b'), dict(data, season=2),
                    dict(data, date='20261213'), dict(data, date='2026-02-29'),
                    dict(data, date=None), dict(data, days=True), dict(data, days=0),
                    dict(data, days=1.5), dict(data, days=10**20)):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, '[一-龥]'):
                aggregate(bad, [])

    def test_invalid_record(self):
        for field, values in {
            'id': ('', ' ', '0', 1, None),
            'placement': (True, 1.0, 0, 7, '3', None),
            'date': ('2026-12-06', '2026-12-14', '2026-12-32', '20261213', None),
            'heroes': ([], '瑶', ['瑶', '瑶'], [''], [' 周瑜'], [1], [{}], None),
        }.items():
            for value in values:
                data = sample((2, ['周瑜']), (1, ['周瑜', '瑶']))
                data['matches'][1][field] = value
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, '[一-龥]'):
                    aggregate(data, [])


if __name__ == '__main__':
    unittest.main()
