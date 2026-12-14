from contextlib import closing, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from catalog import digest
from public_api import API
from updates import next_plan, read_plan
from wxq import Metrics, analyse, build, supplement


class ValidationTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'stats.json'
        self.stats = json.loads(Path('example/stats.json').read_bytes())
        self.known = {h for team in self.stats['lineups'] for h in team['heroes']}
        self.heroes = {i: dict(name=h) for i, h in enumerate(sorted(self.known))}
        self.tags = {i: {} for i in self.heroes}

    def analyse(self):
        return analyse(self.stats, self.heroes, self.tags)

    def test_six_places_and_manual_rounding(self):
        for rank in (2.794, 2.8, 4.1, 4.107):
            Metrics(1000, 20, 50, rank)
        for values in ([6586, 100, 100, 6], [1000, 20, 50, 2.78], [1000, 20, 50, 4.12], [1, 0, 0]):
            self.stats['contrasts'][0]['present'] = values
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, 'contrasts 第 1 行 present'):
                self.analyse()

    def test_skipped_and_plan_use_same_validation(self):
        task = dict(core=['貂蝉'], partner='吕布')
        clash = dict(core=['蔡文姬', '貂蝉'], partner='吕布')
        for bad in (None, {}, dict(task, partner='未知'), dict(task, core=[]), dict(task, core=['貂蝉'] * 2),
                    dict(task, core=['吕布']), dict(task, partner=[]), task, clash):
            self.stats['skipped'] = [task, bad]
            self.path.write_text(json.dumps(self.stats))
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, 'skipped 第 2 行'):
                    self.analyse()
                with self.assertRaisesRegex(ValueError, r'stats\.json skipped 第 2 行'):
                    read_plan(self.path, self.stats['version'], self.known)
        self.stats['skipped'] = [dict(task, reason='无样本')]
        _, _, candidates, _ = self.analyse()
        plan = next_plan(self.stats, candidates)
        self.path.write_text(json.dumps(plan))
        self.assertIn(task, plan['contrasts'])
        self.assertEqual(read_plan(self.path, plan['version'], self.known), plan['contrasts'])

    def test_integer_counts_and_legacy_precision(self):
        row = self.stats['contrasts'][0]
        for name, values in [('登顶率', [500, 40.1, 76, 2.5]), ('前三率', [500, 40, 75.5, 2.5])]:
            row['present'] = values
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, f'present {name}.*整数人数'):
                self.analyse()
        row['present'] = [1250, 40.1, 75.5, 2.5]
        self.analyse()
        at = '2026-12-13T15:00:00+08:00'
        self.stats.update(source=API, captured_at=at, contrasts=[row])
        self.analyse()  # 旧批次完全没有行时间，只有一位精度。
        self.stats.update(started_at=at, lineups=[dict(self.stats['lineups'][2], metrics=[1000, 30, 60, 3])])
        row.update(present_at=at, absent_at=at, absent=[1000, 20, 50, 3.5])
        with self.assertRaisesRegex(ValueError, 'present 登顶率.*整数人数'):
            self.analyse()
        row['present'] = [1250, 40.08, 75.52, 2.5]
        self.analyse()

    def test_timed_capture_requires_both_query_times_in_every_row(self):
        at = '2026-12-13T15:00:00+08:00'
        self.stats.update(source=API, started_at=at, captured_at=at)
        for row in self.stats['contrasts']:
            row.update(present_at=at, absent_at=at)
        for key in ('present_at', 'absent_at'):
            del self.stats['contrasts'][1][key]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, f'contrasts 第 2 行 {key}'):
                self.analyse()
            self.stats['contrasts'][1][key] = at
        for row in self.stats['contrasts']:
            del row['present_at'], row['absent_at']
        with self.assertRaisesRegex(ValueError, 'contrasts 第 1 行 present_at'):
            self.analyse()

    def test_weighted_metrics_on_main_and_supplement(self):
        for team in self.stats['lineups']:
            team['metrics'][0] = 10000
        at = '2026-12-13T15:00:00+08:00'
        end = '2026-12-13T15:01:00+08:00'
        yes = [8000, 40, 70, 2.5]
        screen = dict(core=['貂蝉'], goal='first', base=[20000, 28.01, 58.01, 3.1001], at=at,
                      partners=[dict(hero='吕布', metrics=yes)])
        row = dict(core=screen['core'], partner='吕布', present=yes, present_at=at, absent_at=at,
                   absent=[12000, 20, 50, 3.5])
        self.stats.update(source=API, captured_at=at, screens=[screen], contrasts=[row])
        self.analyse()
        row['absent'] = [12001, 18, 48, 3.4]
        self.analyse()  # 滚动窗口导致人数不齐时不能直接还原初筛。
        self.stats['contrasts'] = []
        _, _, candidates, trials = self.analyse()
        for field, absent in [('登顶率', [12000, 19.99, 50, 3.5]), ('前三率', [12000, 20, 49.99, 3.5]),
                              ('平均名次', [12000, 20, 50, 3.4999])]:
            row['absent'] = absent
            with self.subTest(field=field):
                self.stats['contrasts'] = [row]
                with self.assertRaisesRegex(ValueError, f'加权{field}'):
                    self.analyse()
                self.stats['contrasts'] = []
                extra = dict(self.stats, screens=[], contrasts=[row], started_at=at, captured_at=end)
                with self.assertRaisesRegex(ValueError, f'加权{field}'):
                    supplement(self.stats, extra, self.heroes, self.tags, candidates, trials)
                self.assertFalse(trials)

    def build(self):
        self.path.write_text(json.dumps(self.stats))
        with redirect_stdout(StringIO()) as output:
            build(SimpleNamespace(command='build', folder=Path('example'), stats=self.path,
                                  related=[], out=self.path.parent / 'out'))
        return Path(output.getvalue().strip())

    def test_foreign_build_with_its_own_checksums(self):
        target = self.build()
        self.stats['days'] += 1
        other = self.build()
        self.stats['days'] -= 1
        shutil.copytree(other, target, dirs_exist_ok=True)
        with self.assertRaises(ValueError):
            self.build()
        self.assertEqual((target / 'stats.json').read_bytes(), (other / 'stats.json').read_bytes())

    def test_checksums_cannot_authorize_changed_outputs(self):
        folder = self.build()
        manifest = folder / 'checksums.json'
        checks = json.loads(manifest.read_bytes())

        def resign(path):
            checks[path.name] = digest(path.read_bytes())
            manifest.write_text(json.dumps(checks))

        stats = folder / 'stats.json'
        stats.write_text(json.dumps(self.stats, sort_keys=True))
        resign(stats)
        self.assertEqual(self.build(), folder)
        for name, change in [('report.md', '改动'), ('index.html', '改动'), ('stats.json', '{}'),
                             ('study.sqlite', "UPDATE snapshot SET metadata='{}'")]:
            with self.subTest(change=change, name=name):
                path = folder / name
                original = path.read_bytes()
                if name == 'study.sqlite':
                    with closing(sqlite3.connect(path)) as db, db:
                        db.execute(change)
                else:
                    path.write_text(change)
                resign(path)
                changed = path.read_bytes()
                with self.assertRaises(ValueError):
                    self.build()
                self.assertEqual(path.read_bytes(), changed)
                path.write_bytes(original)
                resign(path)

    def test_sqlite_checksum_covers_non_metadata_tables(self):
        folder = self.build()
        with closing(sqlite3.connect(folder / 'study.sqlite')) as db, db:
            db.execute('DELETE FROM rankings')
        with self.assertRaisesRegex(ValueError, r'study\.sqlite'):
            self.build()
