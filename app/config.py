"""설정값. 웹 앱의 설정 화면(data/settings.json) > 환경변수 > 기본값 순서로 적용돼요."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("LN_DATA_DIR", ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = DATA_DIR / "settings.json"

DEFAULTS = {
    # OpenAI 호환 LLM 서버 (LM Studio 기본 1234, Ollama는 http://localhost:11434/v1)
    "llm_url": os.environ.get("LN_LLM_URL", "http://localhost:1234/v1"),
    "llm_model": os.environ.get("LN_LLM_MODEL", "lecture-llm"),
    "llm_api_key": os.environ.get("LN_LLM_API_KEY", ""),
    "llm_thinking_off": True,  # Gemma 4 / Qwen3 생각 모드 끄기 (빠르고 JSON이 잘 나와요)
    # Whisper
    "whisper_model": os.environ.get("LN_WHISPER_MODEL", "large-v3-turbo"),
    "whisper_device": os.environ.get("LN_WHISPER_DEVICE", "auto"),  # auto | cuda | cpu
    "whisper_compute": os.environ.get("LN_WHISPER_COMPUTE", "auto"),  # auto | int8_float16 | float16 | int8
}
# 한 번에 LLM에 넣을 받아쓰기 조각 길이(글자 수)
CHUNK_CHARS = int(os.environ.get("LN_CHUNK_CHARS", "6000"))


def _load():
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def get(key):
    v = _load().get(key)
    return DEFAULTS[key] if v in (None, "") and key in DEFAULTS else v


def all_settings():
    s = _load()
    return {k: s.get(k, v) if s.get(k) not in (None, "") else v for k, v in DEFAULTS.items()}


def save(**kw):
    s = _load()
    s.update({k: v for k, v in kw.items() if k in DEFAULTS})
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(SETTINGS_FILE)
    return all_settings()
