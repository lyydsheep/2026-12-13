import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class UpdateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / 'history'
        self.matches = self.root / 'input.json'
        self.data = json.loads(Path('example/matches.json').read_bytes())

    def update(self, valid=True, plan='example/stats.json'):
        self.matches.write_text(json.dumps(self.data))
        proc = subprocess.run([sys.executable, 'wxq.py', 'update', 'example', plan,
                               '--matches', self.matches, '--out', self.out],
                              capture_output=True, text=True)
        if not valid:
            self.assertEqual(proc.returncode, 2)
            self.assertNotIn('Traceback', proc.stderr)
            return proc.stderr
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return Path(proc.stdout.strip())

    def test_local_replay_and_history(self):
        result = self.update()
        self.assertEqual(self.update(), result)
        stats = json.loads((result / 'stats.json').read_bytes())
        self.assertEqual(stats['source'], 'local:matches')
        self.assertEqual(len(stats['contrasts']), 5)
        self.assertNotIn('matches', stats)
        report = (result / 'report.md').read_text()
        self.assertNotIn('datawxq.com', report)
        self.assertNotIn('暂缓推荐', report)
        queries = result / 'queries.json'
        next_batch = self.update(plan=queries)
        self.assertTrue(any(t['core'] == ['貂蝉'] and t['partner'] == '吕布'
                            for t in json.loads(queries.read_bytes())['contrasts']))
        replay = subprocess.check_output([sys.executable, 'wxq.py', 'build', 'example',
                                          next_batch / 'stats.json', '--out', self.out], text=True)
        self.assertEqual(Path(replay.strip()), next_batch)
        self.data['matches'][0]['placement'] = 3
        self.assertNotEqual(self.update(), result)
        self.assertEqual(json.loads((result / 'stats.json').read_bytes()), stats)

    def test_failure_before_publication(self):
        del self.data['version']
        self.assertIn(f"{self.matches} 缺少字段 'version'", self.update(False))
        self.data['version'] = 'old'
        self.update(False)
        self.data['version'] = 'v261210'
        self.data['matches'][0]['heroes'][0] = '不存在的英雄'
        self.update(False)
        self.assertFalse(self.out.exists())

    def test_default_does_not_connect(self):
        result = subprocess.run([sys.executable, 'wxq.py', 'update', 'example', 'example/stats.json'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('--matches', result.stderr)
