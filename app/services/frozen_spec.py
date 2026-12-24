"""Immutable frozen Stage C research pipeline configuration (sourced from Pipeline Freeze v1.1)."""

import hashlib

ASR_MODEL_ID = "Systran/faster-whisper-large-v3"
ASR_REVISION = "edaa852ec7e145841d8ffdb056a99866b5f0a478"
ASR_SETTINGS = {
    "model_id": ASR_MODEL_ID,
    "revision": ASR_REVISION,
    "device": "cuda",
    "compute_type": "float16",
    "language": "en",
    "task": "transcribe",
    "beam_size": 5,
    "vad_filter": True,
    "word_timestamps": True,
}

CHUNK_WORDS = 180
CHUNK_HASH_DELIMITER = "\n<<<CHUNK>>>\n"

SUMMARISER_MODEL_ID = "Qwen/Qwen2.5-1.5B-Instruct"
SUMMARISER_REVISION = "989aa7980e4cf806f80c7fef2b1adb7bc71aa306"
QWEN_PROMPT_HASH = "bf05deba60"
QWEN_SYSTEM_PROMPT = (
    "You write concise, factually faithful English lecture study notes from noisy automatic speech "
    "recognition (ASR) transcript segments. Preserve exact technical terms, definitions, formulas, "
    "numbers, code identifiers, examples, and causal or contrasting relationships (such as X vs. Y, "
    "if/then, or negations). Do NOT invent facts, add external background knowledge, or extrapolate "
    "beyond the segment. Omit greetings, website banners, and spoken disfluencies. Write only the "
    "notes as clear statements or short bullet points without introductory or closing chatter."
)
QWEN_USER_PROMPT_TEMPLATE = (
    "Summarize only the substantive technical content from this lecture transcript segment "
    "(if the segment contains only course logistics or noise, state that briefly in one factual sentence). "
    "Keep all stated numbers, probabilities, equations, named concepts, and distinctions faithful to the transcript:\n\n"
    "{source_text}"
)
SUMMARISER_SETTINGS = {
    "model_id": SUMMARISER_MODEL_ID,
    "revision": SUMMARISER_REVISION,
    "device": "cuda",
    "dtype": "float16",
    "prompt_hash": QWEN_PROMPT_HASH,
    "max_input_tokens": 2048,
    "truncation": False,
    "do_sample": False,
    "min_new_tokens": None,
    "max_new_tokens": 256,
    "repetition_penalty": 1.0,
    "bos_token_id": 151643,
    "pad_token_id": 151643,
    "eos_token_id": [151645, 151643],
}

TRANSLATION_MODEL_ID = "facebook/nllb-200-distilled-600M"
TRANSLATION_REVISION = "f8d333a098d19b4fd9a8b18f94170487ad3f821d"
NLLB_SOURCE_LANG = "eng_Latn"
NLLB_TARGETS = {
    "hi": {"code": "hin_Deva", "forced_bos_token_id": 256068},
    "ur": {"code": "urd_Arab", "forced_bos_token_id": 256190},
}
TRANSLATION_SETTINGS = {
    "model_id": TRANSLATION_MODEL_ID,
    "revision": TRANSLATION_REVISION,
    "source_language": NLLB_SOURCE_LANG,
    "targets": NLLB_TARGETS,
    "max_input_tokens": 512,
    "max_new_tokens": 512,
    "do_sample": False,
    "num_beams": 1,
    "no_repeat_ngram_size": 0,
    "length_penalty": 1.0,
}


def compute_chunks_sha256(chunks: list[str]) -> str:
    payload = CHUNK_HASH_DELIMITER.join(chunks).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def chunk_asr_words(text: str, chunk_words: int = CHUNK_WORDS) -> list[str]:
    words = text.split()
    if not words:
        return []
    return [" ".join(words[i : i + chunk_words]) for i in range(0, len(words), chunk_words)]
