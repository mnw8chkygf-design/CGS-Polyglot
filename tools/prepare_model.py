"""Build-time only: fetch pinned official OPUS-MT weights and convert to INT8."""
import concurrent.futures
import hashlib
import json
import os
import pathlib
import shutil
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
REV = 'bb09c99d180016eac6819df3dae68edb1690fdee'
REPO = 'Helsinki-NLP/opus-mt-en-ru'
DEST = ROOT / 'tools' / 'upstream-model'
OUT = ROOT / 'models' / 'opus-mt-en-ru-int8'
NAMES = ['README.md', 'config.json', 'generation_config.json', 'pytorch_model.bin', 'source.spm', 'target.spm', 'tokenizer_config.json', 'vocab.json']


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    api = json.load(urllib.request.urlopen(f'https://huggingface.co/api/models/{REPO}/revision/{REV}?blobs=true'))
    entries = {x['rfilename']: x for x in api['siblings']}
    def download(name):
        p = DEST / name
        expected = entries[name].get('lfs', {}).get('sha256')
        if not p.exists():
            tmp = p.with_suffix(p.suffix + '.part')
            urllib.request.urlretrieve(f'https://huggingface.co/{REPO}/resolve/{REV}/{name}', tmp)
            tmp.replace(p)
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        if expected and actual != expected:
            raise ValueError(f'Hash mismatch: {name}')
        print(name, actual, flush=True)
        return name, actual
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        hashes = dict(pool.map(download, NAMES))
    # Torch is only needed for conversion, never shipped to players.
    try:
        import torch
    except ImportError:
        import sysconfig
        global_site = pathlib.Path(sys.base_prefix) / 'Lib' / 'site-packages'
        sys.path.append(str(global_site))
    from model_converter import ModelConverter
    if not (OUT / 'model.bin').exists():
        old_cwd = pathlib.Path.cwd()
        try:
            # SentencePiece's Windows file API does not accept Cyrillic paths.
            os.chdir(DEST)
            ModelConverter('.', copy_files=['source.spm', 'target.spm'], trust_remote_code=False).convert('../../models/opus-mt-en-ru-int8', quantization='int8')
        finally:
            os.chdir(old_cwd)
    shutil.copy2(DEST / 'README.md', OUT / 'UPSTREAM-MODEL-CARD.md')
    urllib.request.urlretrieve('https://www.apache.org/licenses/LICENSE-2.0.txt', OUT / 'LICENSE.txt')
    manifest = {'source': f'https://huggingface.co/{REPO}/tree/{REV}', 'revision': REV, 'license': 'Apache-2.0',
                'author': 'Language Technology Research Group, University of Helsinki',
                'changes': 'Converted to CTranslate2 4.6.0; INT8 quantization; weights only, no remote code.',
                'upstream_sha256': hashes,
                'files': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir() if p.is_file()}}
    (OUT / 'provenance.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print('Model ready:', OUT)


if __name__ == '__main__':
    main()
