from contextlib import closing, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from public_api import API
from wxq import build


class FollowupTest(unittest.TestCase):
    def test_supplemental_triples_are_reviewed_in_disjoint_replayable_pages(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        core = ['貂蝉', '蔡文姬']
        partners = ['吕布', '曹操', '甄姬', '周瑜', '瑶', '女娲', '盘古']
        base, yes, no = [2000, 30, 60, 3], [1000, 40, 70, 2.5], [1000, 20, 50, 3.5]
        lineups = [dict(name='合成样本', heroes=core + partners, metrics=base)]
        scope = dict(version='v261210', date='2026-12-13', days=7, source=API, season='S2',
                     segment='顶尖棋手', mode='万象大赛', lineups=lineups)

        def batch(minute, tasks):
            clock = f'2026-12-13T15:{minute:02d}:'
            at = clock + '10+08:00'
            rows = [dict(t, present=yes, absent=no, present_at=at, absent_at=clock + '20+08:00') for t in tasks]
            data = dict(scope, started_at=clock + '00+08:00', captured_at=clock + '55+08:00', contrasts=rows)
            if minute == 0:
                data['screens'] = [dict(core=core, goal='first', base=base, at=at,
                                        partners=[dict(hero=h, metrics=yes) for h in partners])]
            path = root / f'batch-{minute}.json'
            path.write_text(json.dumps(data))
            return path

        tasks = [dict(core=core, partner=h) for h in partners]
        main = batch(0, tasks[:1])

        def replay(*paths):
            with redirect_stdout(StringIO()) as out:
                build(SimpleNamespace(command='build', folder=Path('example'), stats=main,
                                      related=paths, out=root / 'out'))
            return Path(out.getvalue().strip())

        def read(folder, name):
            return json.loads((folder / (name + '.json')).read_bytes())

        original = replay()
        initial = batch(1, read(original, 'followups')['contrasts'])
        a, b = batch(2, tasks[1:4]), batch(3, tasks[4:])
        pending = replay(initial, a, b)
        first, second = [read(pending, name)['contrasts'] for name in ('followups', 'followups-2')]
        self.assertEqual((len(first), len(second)), (10, 2))
        self.assertEqual({t['partner'] for t in (first + second)[::2]}, set(partners[1:]))
        check1, check2 = batch(4, first), batch(5, second)
        half = replay(a, initial, b, check1)
        self.assertEqual(read(half, 'followups')['contrasts'], second)
        final = replay(initial, a, b, check1, check2)
        self.assertEqual(final, replay(check2, b, initial, a, check1))
        self.assertEqual(read(final, 'followups')['contrasts'], [])
        study = read(final, 'performance')
        self.assertEqual(study['boards'], read(pending, 'performance')['boards'])
        self.assertEqual(study['coverage']['reviewed'], 7)
        self.assertEqual(len(study['review']['comparisons']), 14)
        self.assertEqual(study['review']['comparisons'][-1]['review_file'], 'review-3.json')
        self.assertEqual(read(final, 'review-2'), json.loads(check1.read_bytes()))
        self.assertEqual(study['coverage']['answered'], 14)
        self.assertEqual(study['coverage']['hands'], 21)
        hands = read(final, 'hands')['contrasts']
        self.assertEqual(hands, [dict(core=['蔡文姬', h], partner='貂蝉') for h in partners])
        last = batch(6, hands)
        full = replay(last, initial, a, b, check1, check2)
        complete = read(full, 'performance')
        self.assertEqual(complete['pending_reviews'], [])
        self.assertEqual(complete['coverage']['reviewed'], 7)
        self.assertEqual(complete['coverage']['answered'], 21)
        self.assertEqual(complete['comparisons'], study['comparisons'])
        self.assertEqual(complete['boards'], study['boards'])
        self.assertEqual(complete['review']['batches'][-1]['kind'], 'hands')
        self.assertEqual(len(complete['review']['comparisons']), 21)
        with self.assertRaisesRegex(ValueError, '计划'):
            replay(initial, a, b, check1, check2, last, batch(7, hands))
        with closing(sqlite3.connect(final / 'study.sqlite')) as db:
            self.assertEqual(dict(db.execute('SELECT batch, count(*) FROM performance GROUP BY batch')),
                             {'main': 7, 'review': 14})
        with self.assertRaisesRegex(ValueError, '计划'):
            replay(initial, a, b, check1, batch(8, first))
        with self.assertRaisesRegex(ValueError, '时间重叠'):
            replay(initial, a, a)
