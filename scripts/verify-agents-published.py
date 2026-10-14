"""Read-only deployed asset check; does not claim authenticated workflow acceptance."""
import json
from html.parser import HTMLParser
from urllib.request import urlopen

BASE = 'https://agent.purelamp.uk'

class Scripts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = []

    def handle_starttag(self, tag, attrs):
        src = dict(attrs).get('src', '')
        if tag == 'script' and '/app/' in src and 'agents' in src:
            self.paths.append(src)

parser = Scripts()
parser.feed(urlopen(BASE + '/agents', timeout=30).read().decode())
assets = [urlopen(BASE + path, timeout=30).read().decode() for path in parser.paths]
checks = {text: any(text in asset for asset in assets) for text in ('第一次使用', '开始调研', '导出报告（JSON）', '客户反馈')}
print(json.dumps({'page_chunks': len(assets), 'published_ui_checks': checks}, ensure_ascii=True))
assert assets and all(checks.values())
