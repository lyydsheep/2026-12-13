import unittest

from facets import extract


class FacetsTest(unittest.TestCase):
    def test_unknown(self):
        for text in ('', '  ', '未公布。'):
            self.assertEqual(extract(text), dict(triggers=[], targets=[], effects=[], limits=[]))
        with self.assertRaisesRegex(TypeError, '描述必须是字符串'):
            extract(None)

    def test_entry_reference(self):
        self.assertEqual(extract('指定1名英雄，触发其登场效果。'), {
            'triggers': [], 'targets': ['指定1名英雄'],
            'effects': ['触发其登场效果'], 'limits': []})
        result = extract('整备：随机触发1名【三分】英雄的登场效果。')
        self.assertEqual(result['triggers'], ['整备'])
        self.assertIn('随机触发1名【三分】英雄的登场效果', result['effects'])
        self.assertEqual(extract('获得1张其他的登场英雄牌。')['targets'], [])
        result = extract('每回合开始时，触发1次卡牌效果。')
        self.assertEqual(result['triggers'], ['每回合开始时'])
        self.assertEqual(result['effects'], ['触发1次卡牌效果'])

    def test_order_and_duplicates(self):
        text = '登场：获得1次免费刷新。\n整备：获得1张推演战术。登场：获得1次免费刷新。'
        result = extract(text)
        self.assertEqual(result['triggers'], ['登场', '整备'])
        self.assertEqual(result['effects'], ['获得1次免费刷新', '获得1张推演战术'])

    def test_opening(self):
        result = extract('开团：等级最高的3名【三分】英雄获得20%物理和法术吸血。')
        self.assertEqual(result['triggers'], ['开团'])
        self.assertEqual(result['targets'], ['等级最高的3名【三分】英雄'])
        self.assertIn('20%物理和法术吸血', result['effects'][0])
        self.assertEqual(extract('物理吸血+30%。')['effects'], ['物理吸血+30%'])

    def test_awake(self):
        text = '战斗开始时，已觉醒英雄获得25临时等级。若所有己方英雄已觉醒，则再获得30%物理及法术吸血。'
        result = extract(text)
        self.assertIn('已觉醒英雄', result['targets'])
        self.assertIn('若所有己方英雄已觉醒', result['triggers'])
        self.assertIn('临时等级', result['limits'])
        self.assertIn('已觉醒英雄获得25临时等级', result['effects'])
        self.assertIn('使其觉醒进度+1', extract('指定1名英雄，使其觉醒进度+1。')['effects'])

    def test_equipment(self):
        result = extract('每2秒对周围1格敌人造成自身4%最大生命值的法术伤害，并施加灼烧，持续1.5秒。')
        self.assertEqual(result['triggers'], ['每2秒'])
        self.assertIn('周围1格敌人', result['targets'])
        self.assertIn('并施加灼烧', result['effects'])
        self.assertEqual(result['limits'], ['持续1.5秒'])
        self.assertIn('摧毁其首件装备', extract('指定1名英雄，摧毁其首件装备。')['effects'])

    def test_status_counter(self):
        row = extract('本回合己方每施加撕裂/冻结/灼烧效果3次，随机3名英雄等级永久+1。')
        self.assertIn('每施加撕裂/冻结/灼烧效果3次', row['triggers'])
        self.assertEqual(row['effects'], ['随机3名英雄等级永久+1'])

    def test_resources(self):
        text = '使用技能，获得1张镜像牌，每使用4次技能，该技能能量消耗+1。每回合上限3次。'
        result = extract(text)
        self.assertEqual(result['triggers'], ['使用技能', '每使用4次技能'])
        self.assertEqual(result['effects'], ['获得1张镜像牌', '该技能能量消耗+1'])
        self.assertEqual(result['limits'], ['每回合上限3次'])
        self.assertEqual(extract('获得2张开局狂飙。')['triggers'], [])
        self.assertEqual(extract('每回合首次使用效果牌时，获得1能量。')['effects'], ['获得1能量'])


if __name__ == '__main__':
    unittest.main()
