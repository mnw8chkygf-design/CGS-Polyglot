"""Build-only adapter between CTranslate2 4.6 and current Transformers."""
from ctranslate2.converters import TransformersConverter


class ModelConverter(TransformersConverter):
    def load_tokenizer(self, tokenizer_class, model_name_or_path, **kwargs):
        tokenizer = super().load_tokenizer(tokenizer_class, model_name_or_path, **kwargs)
        # Transformers 5 removed this legacy property. CT2 4.6 still reads it
        # for M2M100. Preserve the model's language-token order by token ID.
        if tokenizer.__class__.__name__ == 'M2M100Tokenizer' and not hasattr(tokenizer, 'additional_special_tokens'):
            tokenizer.additional_special_tokens = [
                token for token, _ in sorted(tokenizer.lang_token_to_id.items(), key=lambda item: item[1])
            ]
        return tokenizer
