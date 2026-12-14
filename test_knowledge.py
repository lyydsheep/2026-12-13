from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from knowledge import describe
from mechanics import matched_evidence


class KnowledgeTest(unittest.TestCase):
    def test_separate_awakening_and_previews(self):
        base = {'id': 1, 'name': '测试', 'desc': '登场：获得1次免费刷新。',
                'heroCard': {'awakeingCard': {'id': 3, 'desc': '登场：【三分】英雄等级+2。'}},
                'previewCards': [{'id': 99, 'desc': '每秒被施加一次灼烧'}]}
        item = describe('heroCards', base)
        self.assertEqual(item['references'], [99])
        normal, awake = item['entries']
        self.assertEqual(normal['role'], '基础')
        self.assertEqual(awake['role'], '觉醒')
        self.assertEqual(awake['source_id'], 3)
        self.assertEqual(awake['text'], base['heroCard']['awakeingCard']['desc'])
        self.assertFalse(matched_evidence(item['entries']))

    def test_lord_sources(self):
        ability = dict(id=100, name='测试', desc='回合开始时，获得2能量。')
        card = {'name': '棋手', 'talent': [dict(name='秘技', level=1, cards=[ability])],
                'lordCards': [ability]}
        skill, related = describe('lords', card)['entries']
        self.assertEqual(skill['path'], 'talent[0].cards[0].desc')
        self.assertEqual(skill['level'], 1)
        self.assertEqual(related['path'], 'lordCards[0].desc')
        self.assertEqual(related['role'], '棋手关联卡')

    def test_without_stats(self):
        with tempfile.TemporaryDirectory() as out:
            folder = Path(subprocess.check_output([sys.executable, 'wxq.py', 'knowledge',
                                                   'example', '--out', out], text=True).strip())
            self.assertFalse((folder / 'stats.json').exists())
            rows = json.loads((folder / 'knowledge.json').read_bytes())['cards']
            self.assertEqual(len({row['kind'] for row in rows}), 5)
            self.assertEqual(next(r for r in rows if r['kind'] == 'lords')['entries'], [])
            self.assertIn('本批未提供说明', (folder / 'knowledge.md').read_text())
            with closing(sqlite3.connect(folder / 'study.sqlite')) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM knowledge').fetchone()[0], len(rows))
                self.assertEqual(db.execute('SELECT count(*) FROM contrasts').fetchone()[0], 0)
