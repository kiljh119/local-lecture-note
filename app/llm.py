"""OpenAI 호환 로컬 LLM 클라이언트."""
import json
import re

import requests

from . import config


class LLMError(RuntimeError):
    pass


def _headers():
    key = config.get("llm_api_key")
    return {"Authorization": f"Bearer {key}"} if key else {}


def chat(messages, temperature=0.3, max_tokens=2048, json_mode=False):
    url = config.get("llm_url").rstrip("/")
    body = {
        "model": config.get("llm_model"),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if config.get("llm_thinking_off"):
        body["reasoning_effort"] = "none"  # Gemma 4 / Qwen3 생각 모드 끄기
    try:
        r = requests.post(f"{url}/chat/completions", json=body, headers=_headers(), timeout=900)
    except requests.ConnectionError as e:
        raise LLMError(
            f"LLM 서버({url})에 연결할 수 없어요. LM Studio(또는 Ollama) 서버를 켜고 모델을 로드하세요. 설정 화면에서 주소를 확인할 수 있어요."
        ) from e
    if r.status_code == 400 and "reasoning" in r.text and "reasoning_effort" in body:
        # 생각 모드 옵션을 모르는 서버면 빼고 다시
        body.pop("reasoning_effort")
        r = requests.post(f"{url}/chat/completions", json=body, headers=_headers(), timeout=900)
    if r.status_code != 200:
        raise LLMError(f"LLM 오류 {r.status_code}: {r.text[:300]}")
    msg = r.json()["choices"][0]["message"]
    text = msg.get("content") or ""
    if not text.strip() and msg.get("reasoning_content"):
        text = msg["reasoning_content"]
    return text.strip()


def ask(system, user, **kw):
    return chat([{"role": "system", "content": system}, {"role": "user", "content": user}], **kw)


def _objects(text):
    """'{...}, {...}, {...}' 처럼 대괄호 없이 객체만 늘어놓은 답 → 객체 목록 (2개 이상일 때만)."""
    dec, i, items = json.JSONDecoder(), text.find("{"), []
    if i == -1:
        return None
    while i < len(text):
        while i < len(text) and text[i] in " \r\n\t,":
            i += 1
        if i >= len(text) or text[i] != "{":
            break
        try:
            obj, i = dec.raw_decode(text, i)
        except json.JSONDecodeError:
            break
        items.append(obj)
    return items if len(items) >= 2 else None


def as_list(res, *keys):
    """모델 답을 항목 목록으로: [..] 그대로 / {"concepts":[..]} / {"아무키":[..]} / 항목 하나짜리 {..}."""
    if isinstance(res, list):
        return [x for x in res if isinstance(x, dict)]
    if isinstance(res, dict):
        for k in keys:
            if isinstance(res.get(k), list):
                return as_list(res[k])
        lists = [v for v in res.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if lists:
            return as_list(max(lists, key=len))
        return [res]
    return []


_LATEX_CMD = re.compile(r"(?<!\\)\\(?=[a-zA-Z]{2,})(?!n[A-Z])")


def _fix_latex(text):
    """JSON 안의 LaTeX 명령(\\frac, \\begin, \\times…)은 역슬래시가 하나면 \\f·\\b·\\t 같은 제어 문자로 읽혀요 → 두 개로.
    (\\n 다음 영어 대문자는 진짜 줄바꿈으로 두어요)"""
    text = _LATEX_CMD.sub(r"\\\\", text)
    # JSON에서 허용되지 않는 \x (예: \0, \&, \,)도 글자 그대로 남게
    return re.sub(r"(?<!\\)((?:\\\\)*)\\(?![\\/\"bfnrtu])", r"\1\\\\", text)


def _extract_json(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.M)
    text = _fix_latex(text)
    if text.lstrip().startswith("{"):
        many = _objects(text)  # 대괄호를 빼먹은 배열
        if many:
            return many
    first = min((i for i in (text.find("["), text.find("{")) if i != -1), default=-1)
    order = (("{", "}"), ("[", "]")) if first != -1 and text[first] == "{" else (("[", "]"), ("{", "}"))
    for opener, closer in order:
        s, e = text.find(opener), text.rfind(closer)
        if s != -1 and e > s:
            cand = text[s : e + 1]
            try:
                return json.loads(cand)
            except json.JSONDecodeError:
                # 흔한 오류: 끝의 쉼표
                try:
                    return json.loads(re.sub(r",\s*([\]}])", r"\1", cand))
                except json.JSONDecodeError:
                    pass
        if opener == "[" and text.lstrip().startswith("["):
            salvaged = _salvage_array(text)  # 배열이 중간에 끊긴 경우 (객체 하나로 오인하기 전에)
            if salvaged:
                return salvaged
    raise LLMError("JSON 파싱 실패: " + text[:200])


def _salvage_array(text):
    """출력이 길이 제한에 걸려 중간에 끊긴 JSON 배열에서, 끝까지 완성된 객체들만 건져요."""
    s = text.find("[")
    if s == -1:
        return None
    dec, i, items = json.JSONDecoder(), s + 1, []
    while i < len(text):
        while i < len(text) and text[i] in " \r\n\t,":
            i += 1
        if i >= len(text) or text[i] != "{":
            break
        try:
            obj, i = dec.raw_decode(text, i)
        except json.JSONDecodeError:
            break  # 여기서 끊김 → 앞까지만
        items.append(obj)
    return items or None


def ask_json(system, user, retries=2, **kw):
    last = None
    for _ in range(retries + 1):
        out = ask(system + "\n반드시 유효한 JSON만 출력하세요. 설명이나 코드블록 없이.", user, **kw)
        try:
            return _extract_json(out)
        except LLMError as e:
            last = e
    raise last


def list_models(url=None, api_key=None):
    url = (url or config.get("llm_url")).rstrip("/")
    key = config.get("llm_api_key") if api_key is None else api_key
    r = requests.get(f"{url}/models", headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=4)
    r.raise_for_status()
    return [m["id"] for m in r.json().get("data", [])]


_health_cache = {"t": 0, "v": None}


def health():
    """LLM 서버 상태 (10초 캐시, 1.5초 안에 답 없으면 꺼진 것으로)."""
    import time

    if _health_cache["v"] and time.time() - _health_cache["t"] < 10:
        return _health_cache["v"]
    model = config.get("llm_model")
    try:
        url = config.get("llm_url").rstrip("/")
        key = config.get("llm_api_key")
        r = requests.get(f"{url}/models", headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=1.5)
        r.raise_for_status()
        ids = [m["id"] for m in r.json().get("data", [])]
        v = {"ok": True, "models": ids, "configured": model, "loaded": model in ids}
    except Exception as e:  # noqa: BLE001
        v = {"ok": False, "error": str(e), "configured": model}
    _health_cache.update(t=time.time(), v=v)
    return v
