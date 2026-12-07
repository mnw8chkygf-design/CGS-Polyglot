"""Build-only pinned M2M100 weights. Never execute downloaded Python code."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
REPO = 'facebook/m2m100_418M'
REV = '55c2e61bbf05dfb8d7abccdc3fae6fc8512fd636'
DEST = ROOT / 'tools/upstream-m2m100'
OUT = ROOT / 'models/m2m100-int8'
NAMES = ['README.md', 'config.json', 'generation_config.json', 'pytorch_model.bin',
         'sentencepiece.bpe.model', 'special_tokens_map.json', 'tokenizer_config.json', 'vocab.json']

def main():
    DEST.mkdir(parents=True, exist_ok=True)
    meta = json.load(urllib.request.urlopen(f'https://huggingface.co/api/models/{REPO}/revision/{REV}?blobs=true'))
    entries = {x['rfilename']: x for x in meta['siblings']}
    def download(name):
        p = DEST / name
        if not p.exists():
            tmp = p.with_suffix(p.suffix + '.part')
            urllib.request.urlretrieve(f'https://huggingface.co/{REPO}/resolve/{REV}/{name}', tmp)
            tmp.replace(p)
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        expected = entries[name].get('lfs', {}).get('sha256')
        if expected and actual != expected:
            raise ValueError('Hash mismatch: ' + name)
        print(name, actual, flush=True)
        return name, actual
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        hashes = dict(pool.map(download, NAMES))
    # Conversion dependencies are build-only, never bundled with the mod.
    sys.path.append(str(Path(sys.base_prefix) / 'Lib/site-packages'))
    from model_converter import ModelConverter
    if not (OUT / 'model.bin').exists():
        old = Path.cwd()
        try:
            os.chdir(DEST)
            ModelConverter('.', copy_files=['sentencepiece.bpe.model', 'vocab.json'],
                                  trust_remote_code=False).convert('../../models/m2m100-int8', quantization='int8')
        finally:
            os.chdir(old)
    shutil.copy2(DEST / 'README.md', OUT / 'UPSTREAM-MODEL-CARD.md')
    urllib.request.urlretrieve('https://raw.githubusercontent.com/facebookresearch/fairseq/main/LICENSE', OUT / 'LICENSE.txt')
    provenance = {'source': f'https://huggingface.co/{REPO}/tree/{REV}', 'revision': REV, 'license': 'MIT',
                  'changes': 'Converted to CTranslate2 INT8, no remote code', 'upstream_sha256': hashes,
                  'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir() if p.is_file()}}
    (OUT / 'provenance.json').write_text(json.dumps(provenance, indent=2), encoding='utf-8')
    print('MULTILINGUAL MODEL READY', flush=True)

if __name__ == '__main__':
    main()
