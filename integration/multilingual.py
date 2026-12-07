"""Keyless multilingual CPU inference; only CT2 and SentencePiece at runtime."""
import json
import re
from pathlib import Path
import polyglot as core
from integration.languages import LANGUAGES, MODEL_REV


class MultilingualEngine(core.LocalEngine):
    def __init__(self, language, glossary=None):
        import ctranslate2
        import sentencepiece
        self.language = language
        self.target = LANGUAGES[language][1]
        self.glossary = glossary or {}
        path = core.HOME / 'models/m2m100-int8'
        if not (path / 'model.bin').is_file():
            raise ValueError('Multilingual offline model missing. Install the Offline edition.')
        self.tokenizer = sentencepiece.SentencePieceProcessor(model_proto=(path / 'sentencepiece.bpe.model').read_bytes())
        self.vocabulary = json.loads((path / 'vocab.json').read_text(encoding='utf-8'))
        files = {p.name: p.read_bytes() for p in path.iterdir() if p.name in
                 ('model.bin', 'config.json', 'shared_vocabulary.json', 'source_vocabulary.json', 'target_vocabulary.json')}
        self.translator = ctranslate2.Translator('m2m100-' + MODEL_REV, files=files,
                                              device='cpu', compute_type='int8', inter_threads=1, intra_threads=1)

    def prose(self, text):
        if not text.strip() or not re.search('[A-Za-z]', text) or self.target == 'en':
            return text
        left, right = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
        # Boundaries keep descriptions intact without truncating model inputs.
        words = text.strip().split()
        chunks, chunk = [], []
        for word in words:
            if len(self.tokenizer.encode(' '.join(chunk + [word]))) > 380:
                if not chunk:
                    raise ValueError('A word exceeds the offline model input limit')
                chunks.append(' '.join(chunk)); chunk = []
                if len(self.tokenizer.encode(word)) > 380:
                    raise ValueError('A word exceeds the offline model input limit')
            chunk.append(word)
        if chunk:
            chunks.append(' '.join(chunk))
        output = []
        for part in chunks:
            source = ['__en__'] + self.tokenizer.encode(part, out_type=str) + ['</s>']
            result = self.translator.translate_batch([source], target_prefix=[['__' + self.target + '__']],
                        beam_size=4, max_input_length=0, max_decoding_length=512,
                        repetition_penalty=1.1)[0].hypotheses[0]
            if len(result) >= 512:
                raise ValueError('Offline translation exceeded output limit')
            tokens = [t for t in result if t not in ('<s>', '</s>', '<pad>') and not t.startswith('__')]
            value = self.tokenizer.decode(tokens).strip()
            if not value:
                raise ValueError('The offline model returned an empty translation')
            output.append(value)
        return left + ' '.join(output) + right
