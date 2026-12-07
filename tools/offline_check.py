"""Real-model regression check: no outbound socket connections allowed."""
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def deny_network(event, args):
    if event == 'socket.connect':
        raise RuntimeError('Network access forbidden by offline test')

sys.addaudithook(deny_network)
from polyglot import HOME, LocalEngine, PROTECTED

engine = LocalEngine()
examples = [
    'Level Scrolling', 'A new adventure awaits your company.',
    'This feature increases game sales by %s%%.',
    '[b]Welcome[/b], [player_name]! Your company has {count} fans.',
    'Ray Tracing', 'Adaptive Procedural Generation',
]
results = []
for source in examples:
    result = engine.translate(source)
    assert result and re.search('[\u0400-\u04ff]', result), (source, result)
    assert PROTECTED.findall(source) == PROTECTED.findall(result)
    results.append({'source': source, 'translation': result})
assert engine.translate('Ray Tracing') == 'Трассировка лучей'
(HOME / 'evidence').mkdir(exist_ok=True)
(HOME / 'evidence' / 'offline-check.json').write_text(json.dumps({'passed': True, 'network': 'socket.connect denied', 'examples': results}, ensure_ascii=False, indent=2), encoding='utf-8')
print('Offline real-model checks: PASS')
