import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from lib.brands import load_registry, head_window  # noqa: E402
from lib.classify import clothing_type, is_belt_product  # noqa: E402


class RegistryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = load_registry()

    def test_tag_with_suffix(self):
        self.assertEqual(self.reg.match_tag('Fendi 芬迪鞋子')['brand'], 'Fendi')
        self.assertEqual(self.reg.match_tag('Nike Shoes 耐克')['brand'], 'Nike')
        self.assertEqual(self.reg.match_tag('Rolex 劳力士')['brand'], 'Rolex')
        self.assertEqual(self.reg.match_tag('THE NORTH FACE羽绒服')['brand'], 'The North Face')

    def test_tag_type_only(self):
        self.assertIsNone(self.reg.match_tag('Jacket夹克'))
        self.assertIsNone(self.reg.match_tag("Ladies' wear女装"))

    def test_short_alias_not_inside_word(self):
        self.assertEqual(self.reg.match_text('BVLGARI 包')['brand'], 'Bvlgari')
        self.assertNotEqual(self.reg.match_text('bvlgar 包'), 'LV')

    def test_head_codes(self):
        cases = {
            '秋冬P270 BC 高端定制 牛仔裤': 'Brunello Cucinelli',
            '秋冬P270 LP 高端品质': 'Loro Piana',
            '秋冬P590 PD 绵羊皮': 'Prada',
            '早春p230 VER 短袖': 'Versace',
            '秋冬P270 BBR 夹克': 'Burberry',
            '秋冬P290 ZZ 圆领': 'Z Zegna',
        }
        for title, brand in cases.items():
            hit = self.reg.match_text(title)
            self.assertEqual(hit['brand'], brand, title)

    def test_body_short_code_ignored(self):
        title = '男士夹克 高端定制 ' + 'x' * 60 + ' BC'
        hit = self.reg.match_text(title)
        self.assertTrue(hit is None or hit['brand'] != 'Brunello Cucinelli')

    def test_nicknames(self):
        self.assertEqual(self.reg.match_text('小香风外套')['brand'], 'Chanel')
        self.assertEqual(self.reg.match_text('双G扣腰带')['brand'], 'Gucci')

    def test_ambiguous_code(self):
        self.assertEqual(self.reg.match_text('早春p300 AJ 高端定制 牛仔裤')['brand'], 'Armani')
        self.assertEqual(self.reg.match_text('AJ1 篮球鞋 乔丹')['brand'], 'Air Jordan')

    def test_no_single_char_alias(self):
        hit = self.reg.match_text('后领有绒 高领卫衣')
        self.assertTrue(hit is None or hit['brand'] != 'The Whoo')

    def test_jeans_keep_brand(self):
        key, name, brand = clothing_type('秋冬P270 BC 弹力牛仔裤')
        self.assertEqual((key, brand), ('jeans', 'Brunello Cucinelli'))

    def test_unbranded_belt_kept(self):
        self.assertTrue(is_belt_product('头层牛皮 自动扣 男士腰带'))
        self.assertFalse(is_belt_product('组合图 腰带'))

    def test_head_window_strips_decoration(self):
        self.assertIn('BC', head_window('秋冬P270 BC 🔥🔥高端品质'))

    def test_registry_consistency(self):
        for name, meta in self.reg.brands.items():
            for alias in meta.get('aliases') or []:
                self.assertEqual(self.reg.aliases.get(alias.lower()), name, f'{name}/{alias}')


if __name__ == '__main__':
    unittest.main()
