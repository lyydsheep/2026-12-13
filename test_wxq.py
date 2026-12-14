import hashlib
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from public_api import API


class ResearchTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / 'input'
        shutil.copytree('example', self.src)
        self.stats = self.src / 'stats.json'
        self.data = json.loads(self.stats.read_text())

    def build(self, valid=True, review=None):
        self.stats.write_text(json.dumps(self.data, ensure_ascii=False))
        command = [sys.executable, 'wxq.py', 'build', self.src, self.stats]
        if review is not None:
            file = self.root / 'review.json'
            file.write_text(json.dumps(review))
            command.append(file)
        result = subprocess.run([*command, '--out', self.root / 'out'], capture_output=True, text=True)
        if valid:
            self.assertEqual(result.returncode, 0, result.stderr)
            return Path(result.stdout.strip())
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('Traceback', result.stderr)

    def test_replay(self):
        folder = self.build()
        self.assertEqual(self.build(), folder)
        report = (folder / 'report.md').read_text()
        for fragment in ('+21.2', '+15.4', '+1.8', '+0.9', '-0.7', '100级', '吸血',
                         '觉醒', '神性', '低于基线', '不代表因果', '12072', '4665'):
            self.assertIn(fragment, report)
        db = sqlite3.connect(folder / 'study.sqlite')
        self.addCleanup(db.close)
        self.assertEqual(db.execute('SELECT count(*) FROM contrasts').fetchone()[0], 5)
        self.assertGreater(db.execute('SELECT count(*) FROM candidates').fetchone()[0], 100)
        self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_broken_cache_does_not_report_success(self):
        folder = self.build()
        report = folder / 'report.md'
        report.rename(folder / 'original.md')
        self.build(False)
        report.write_text('手动修改')
        self.build(False)
        self.assertEqual(report.read_text(), '手动修改')

    def test_bad_source_hash_and_fractional_member_id(self):
        teams = self.src / 'teams.json'
        raw = teams.read_bytes()
        teams.write_bytes(raw + b' ')
        self.build(False)
        rows = json.loads(raw)
        rows[0]['heroList'][0]['id'] = float(rows[0]['heroList'][0]['id'])
        teams.write_text(json.dumps(rows))
        manifest = self.src / 'manifest.json'
        content = json.loads(manifest.read_text())
        content['sha256']['teams'] = hashlib.sha256(teams.read_bytes()).hexdigest()
        manifest.write_text(json.dumps(content))
        self.build(False)

    def test_comparisons(self):
        report = (self.build() / 'report.md').read_text()
        for partner, first, top3 in [('吕布', '+21.2', '+33.5'), ('叛誓者·牛魔', '+15.4', '+17.8'),
                                     ('蔡文姬', '+1.8', '-1.1'), ('神巫·云中神君', '+0.9', '-3.5'),
                                     ('盘古', '-0.7', '-6.2')]:
            with self.subTest(partner=partner):
                section = report.split(f'| 排除{partner} |')[1].split('###')[0]
                self.assertIn(f'登顶率相差 {first} 个百分点，前三率相差 {top3}', section)
        self.assertIn('相差 20 条', report)

    def test_no_contrast_is_not_zero(self):
        self.data['contrasts'] = []
        folder = self.build()
        self.assertIn('缺少对照', (folder / 'report.md').read_text())
        self.assertIsNone(self.page(folder)['board'])

    @staticmethod
    def page(folder):
        html = (folder / 'index.html').read_text()
        return json.loads(html.split('id="data">')[1].split('</script>')[0])

    def test_ranked_subset_matches_sqlite_and_report(self):
        folder = self.build()
        study = json.loads((folder / 'performance.json').read_bytes())
        board = self.page(folder)['board']
        self.assertEqual(board['boards'], {'first': [0, 1], 'top3': [1, 0]})
        self.assertEqual(board['boards'], study['boards'])
        self.assertEqual(set(board['entries']), {'0', '1'})
        self.assertEqual(len(study['comparisons']), 5)
        self.assertEqual(board['entries']['0']['count_gap'], 20)
        self.assertEqual(board['entries']['0']['delta']['first'], 21.2)
        self.assertEqual(board['entries']['0']['coverage'], 'full')
        self.assertEqual(board['entries']['1']['present']['count'], 7863)
        self.assertNotIn('建木 · 女娲 · 盘古', board['teams'])
        db = sqlite3.connect(folder / 'study.sqlite')
        self.addCleanup(db.close)
        rows = db.execute("SELECT detail FROM performance WHERE batch='main' ORDER BY ordinal")
        self.assertEqual([json.loads(r[0]) for r in rows], study['comparisons'])
        for goal, ordered in board['boards'].items():
            result = db.execute('SELECT ordinal FROM rankings WHERE goal=? ORDER BY position', (goal,))
            self.assertEqual([r[0] for r in result], ordered)

    def api_fixture(self):
        # 将手录的一位百分数换成相近的、可由整数人数得到的 API 两位百分数。
        for team in self.data['lineups']:
            team['metrics'][0] = 10000
        self.data['contrasts'][0].update(present=[6586, 40.1, 75.49, 2.42], absent=[5506, 18.91, 42.01, 3.75])
        self.data['contrasts'][2]['absent'] = [4665, 28.7, 61.39, 3.03]

    def test_screened_input_matches_present_arm(self):
        self.api_fixture()
        row = self.data['contrasts'][0]
        self.data.update(source=API, contrasts=[row])
        row['present_at'] = '2026-12-13T15:01:00+08:00'
        row['absent_at'] = '2026-12-13T15:01:06+08:00'
        partner = dict(hero='吕布', metrics=list(row['present']), avg_level=178.2)
        screen = dict(core=row['core'], goal='first', base=[12092, 30.45, 60.25, 3.0256],
                      at=row['present_at'], partners=[partner])
        self.data['screens'] = [screen]
        folder = self.build()
        self.assertIn('搭档初筛明细', (folder / 'report.md').read_text())
        self.assertEqual(self.page(folder)['board']['entries']['0']['partner_level'], 178.2)
        for bad in (dict(hero='曹操'), dict(avg_level=-1), dict(metrics=[13000, 20, 50, 3]),
                    dict(metrics=[6586, 39.9, 61, 3])):
            screen['partners'] = [dict(partner, **bad)]
            self.build(False)
        screen['partners'] = [partner, partner]
        self.build(False)

    def test_query_times_must_belong_to_the_same_capture(self):
        self.api_fixture()
        row = self.data['contrasts'][0]
        self.data.update(source=API, started_at='2026-12-13T15:00:00+08:00',
                         captured_at='2026-12-13T15:10:00+08:00', contrasts=[row])
        row.update(present_at='2026-12-13T15:01:04+08:00', absent_at='2026-12-13T15:02:03+08:00')
        folder = self.build()
        self.assertEqual(self.page(folder)['board']['entries']['0']['absent_at'], row['absent_at'])
        for bad in (42, None, '2026-12-13', '2026-12-13T15:00:01', '2026-12-13T15:01:02+07:00',
                    '2026-12-13T14:59:59+08:00', '2026-12-13T15:10:01+08:00', '2026-12-14T15:01:00+08:00'):
            with self.subTest(bad=bad):
                row['absent_at'] = bad
                self.build(False)
        self.assertEqual(list(folder.parent.iterdir()), [folder])

    def test_review_is_separate_and_must_match_full_plan(self):
        self.api_fixture()
        self.data.update(source=API, captured_at='2026-12-13T15:00:00+08:00')
        original = self.build()
        review = deepcopy(self.data)
        a = review['contrasts'][0]
        a.update(present_at='2026-12-13T15:03:03+08:00', absent_at='2026-12-13T15:03:11+08:00')
        b = dict(a, core=['貂蝉', '吕布'], partner='蔡文姬', absent=[2000, 45.3, 78.2, 2.36],
                 absent_at='2026-12-13T15:03:17+08:00')
        review.update(started_at='2026-12-13T15:03:00+08:00', captured_at='2026-12-13T15:05:00+08:00',
                      contrasts=[a, b])
        combined = self.build(review=review)
        self.assertEqual(self.build(review=review), combined)
        self.assertNotEqual(original, combined)
        self.assertEqual((original / 'stats.json').read_bytes(), (combined / 'stats.json').read_bytes())
        self.assertEqual(json.loads((combined / 'review.json').read_bytes()), review)
        board = self.page(combined)['board']
        self.assertEqual(self.page(original)['board']['boards'], board['boards'])
        self.assertEqual(board['entries']['0']['directions'][1]['delta']['first'], -5.2)
        self.assertEqual(board['entries']['1']['directions'], [])
        self.assertFalse(json.loads((combined / 'followups.json').read_bytes())['contrasts'])
        for bad in (dict(date='2026-12-12'), dict(days=1), dict(version='v000000'),
                    dict(segment='普通'), dict(source='local:matches'), dict(contrasts=[a]),
                    dict(contrasts=[a, {k: v for k, v in b.items() if k != 'absent_at'}]),
                    dict(contrasts=[a, dict(b, present_at='2026-12-13T15:03:04+08:00')]),
                    dict(contrasts=[a, dict(b, present=[2000, 40.1, 75.5, 2.42])]),
                    dict(started_at='2026-12-13T14:03:00+08:00')):
            with self.subTest(bad=bad):
                self.build(False, dict(review, **bad))
        self.assertEqual(len(list(combined.parent.iterdir())), 2)
        (combined / 'performance.json').write_text('corrupt')
        self.build(False, review)

    def test_supplement_requires_matching_stratum_and_disjoint_directions(self):
        self.api_fixture()
        row = self.data['contrasts'][2]
        row['present_at'] = '2026-12-13T15:00:00+08:00'
        row['absent_at'] = '2026-12-13T15:00:06+08:00'
        self.data.update(source=API, contrasts=[row], captured_at='2026-12-13T15:01:00+08:00')
        extra = deepcopy(self.data)
        more = dict(core=['貂蝉'], partner='吕布', present=[9000, 40, 70, 2.5],
                    absent=[7737, 18.37, 49.7, 3.6309], present_at='2026-12-13T15:03:00+08:00',
                    absent_at='2026-12-13T15:03:06+08:00')
        extra.update(contrasts=[more], started_at='2026-12-13T15:02:00+08:00',
                     captured_at='2026-12-13T15:04:00+08:00')
        self.data['screens'] = [dict(core=['貂蝉'], base=[16737, 30, 60.61, 3.0228], goal='first', at=row['present_at'],
                                     partners=[dict(hero='蔡文姬', metrics=row['present']),
                                               dict(hero='吕布', metrics=more['present'])])]
        folder = self.build(review=extra)
        self.assertEqual(self.build(review=extra), folder)
        board = self.page(folder)['board']
        self.assertEqual(board['tested'], 2)
        self.assertEqual(board['entries']['1']['present']['count'], 9000)
        self.assertFalse(board['entries']['1']['from_screen'])
        self.assertEqual(json.loads((folder / 'stats.json').read_bytes()), self.data)
        self.assertEqual(json.loads((folder / 'supplement-1.json').read_bytes()), extra)
        self.assertFalse(json.loads((folder / 'queries.json').read_bytes())['contrasts'])
        for bad in (dict(contrasts=[]), dict(contrasts=[row]),
                    dict(contrasts=[dict(more, absent=[100, 20, 51, 3.5])]),
                    dict(contrasts=[dict(more, present=[9000, 41, 70, 2.5])]),
                    dict(contrasts=[dict(more, partner='曹操')]),
                    dict(lineups=extra['lineups'][1:]), dict(mode='其他模式')):
            with self.subTest(key=next(iter(bad))):
                self.build(False, dict(extra, **bad))
        self.assertEqual(list(folder.parent.iterdir()), [folder])

    def test_reject_bad_inputs_without_overwrite(self):
        folder = self.build()
        original = (folder / 'report.md').read_bytes()
        for key, value in [('partner', '牛魔'), ('partner', '貂蝉'), ('present', [0, 1, 2, 4]),
                           ('absent', [20, 70, 60, 3]), ('present', [4, 0, 1, 7])]:
            with self.subTest(key=key, value=value):
                row = self.data['contrasts'][0]
                old = row[key]
                row[key] = value
                self.build(False)
                row[key] = old
        self.data['version'] = 'v260924'
        self.build(False)
        self.assertEqual(original, (folder / 'report.md').read_bytes())
        self.assertEqual(list(folder.parent.iterdir()), [folder])

    def test_candidate_discovery_independent_of_metrics(self):
        self.data['contrasts'] = []
        folder = self.build()
        queue = json.loads((folder / 'candidates.json').read_text())
        pairs = [x for x in queue if set(x['heroes']) == {'周瑜', '神巫·云中神君'}]
        self.assertEqual(len(pairs), 1)
        self.assertIn('灼烧', str(pairs[0]['mechanisms']))


if __name__ == '__main__':
    unittest.main()
