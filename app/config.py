"""설정값. 웹 앱의 설정 화면(data/settings.json) > 환경변수 > 기본값 순서로 적용돼요."""
import json
import os
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parent.parent
FROZEN = getattr(sys, "frozen", False)  # exe로 설치된 경우
APP_HOME = Path(os.environ.get("LN_HOME") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LocalLectureNote")
DATA_DIR = Path(os.environ.get("LN_DATA_DIR") or (APP_HOME / "data" if FROZEN else ROOT / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = DATA_DIR / "settings.json"

DEFAULTS = {
    # builtin = exe에 들어 있는 llama.cpp 엔진, external = LM Studio·Ollama 등 OpenAI 호환 서버
    "llm_provider": os.environ.get("LN_LLM_PROVIDER", "builtin" if FROZEN else "external"),
    # OpenAI 호환 LLM 서버 (LM Studio 기본 1234, Ollama는 http://localhost:11434/v1)
    "llm_url": os.environ.get("LN_LLM_URL", "http://127.0.0.1:1234/v1"),
    "llm_model": os.environ.get("LN_LLM_MODEL", "lecture-llm"),
    "llm_api_key": os.environ.get("LN_LLM_API_KEY", ""),
    "llm_thinking_off": True,  # Gemma 4 / Qwen3 생각 모드 끄기 (빠르고 JSON이 잘 나와요)
    # Whisper
    "whisper_model": os.environ.get("LN_WHISPER_MODEL", "large-v3-turbo"),
    "whisper_device": os.environ.get("LN_WHISPER_DEVICE", "auto"),  # auto | cuda | cpu
    "whisper_compute": os.environ.get("LN_WHISPER_COMPUTE", "auto"),  # auto | int8_float16 | float16 | int8
    # 손글씨 필기 스타일 (app/handstyle.py)
    "hand_font": "pen", "hand_font_path": "", "hand_size": "normal", "paper": "cream", "paper_lines": "ruled", "ink": "blue",
}
# 한 번에 LLM에 넣을 받아쓰기 조각 길이(글자 수)
CHUNK_CHARS = int(os.environ.get("LN_CHUNK_CHARS", "6000"))


def _load():
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


BUILTIN = {"llm_url": f"http://127.0.0.1:{os.environ.get('LN_LLM_PORT', '8766')}/v1", "llm_model": "local", "llm_api_key": ""}


def get(key):
    v = _load().get(key)
    v = DEFAULTS[key] if v in (None, "") and key in DEFAULTS else v
    # 내장 엔진을 쓰면 주소·모델은 고정
    if key in BUILTIN and (_load().get("llm_provider") or DEFAULTS["llm_provider"]) == "builtin":
        return BUILTIN[key]
    return v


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
