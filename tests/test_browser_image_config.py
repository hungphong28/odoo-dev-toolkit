import pathlib
import runpy
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
api = runpy.run_path(str(ROOT / 'bin/max-browser-qa'))

class BrowserImageConfig(unittest.TestCase):
    def test_valid_config(self):
        cfg = dict(environment='dev', url='https://dev.example.invalid',
                   database='example_dev', odoo_version=18)
        self.assertEqual(api['parse_config'](cfg), cfg)
        cfg['image_omissions'] = ['https://assets.example.invalid/icons/help.svg']
        self.assertEqual(api['parse_config'](cfg), cfg)

    def test_invalid_config(self):
        cfg = dict(environment='dev', url='https://dev.example.invalid',
                   database='example_dev', odoo_version=18)
        url = 'https://assets.example.invalid/icons/help.svg'
        for images in (None, url, [url, url], [url+'?x=1'], [url+'#fragment'],
                       ['http://assets.example.invalid/help.svg'],
                       ['https://dev.example.invalid/help.svg'],
                       ['https://user@assets.example.invalid/help.svg'],
                       ['https://assets.example.invalid/icons/a%2Fb.svg'],
                       ['https://assets.example.invalid/icons/../help.svg'],
                       ['https://assets.example.invalid/icons/*'],
                       ['https://assets.example.invalid/']):
            with self.subTest(images=images):
                with self.assertRaises(ValueError):
                    api['parse_config'](dict(cfg,image_omissions=images))

if __name__ == '__main__':
    unittest.main()
