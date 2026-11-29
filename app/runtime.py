"""설치형(exe) 실행 환경: 컴퓨터 확인, 구성요소 내려받기, 내장 LLM 엔진(llama.cpp) 실행.

설치 폴더와 데이터는 %LOCALAPPDATA%\\LocalLectureNote 아래에 둬요.
  engine/   llama.cpp (llama-server.exe)
  models/   GGUF 모델
  cuda/     GPU 받아쓰기용 cuBLAS·cuDNN DLL (NVIDIA, 선택)
  hf/       Whisper 모델 캐시
  data/     강의 데이터
  extension/ 크롬 확장
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

import requests

FROZEN = getattr(sys, "frozen", False)
BASE = Path(os.environ.get("LN_HOME") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LocalLectureNote")
ENGINE = BASE / "engine"
MODELS = BASE / "models"
CUDA = BASE / "cuda"
HF = BASE / "hf"
STATE = BASE / "runtime.json"
LLM_PORT = int(os.environ.get("LN_LLM_PORT", "8766"))
BUILTIN_URL = f"http://127.0.0.1:{LLM_PORT}/v1"
UA = {"User-Agent": "LocalLectureNote"}
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

MODEL_CHOICES = {
    "e4b": {"name": "Gemma 4 E4B (Q4)", "repo": "ggml-org/gemma-4-E4B-it-GGUF", "file": "gemma-4-E4B-it-Q4_0.gguf",
            "size_gb": 4.6, "hint": "VRAM 6GB 이상 또는 RAM 16GB 이상 권장 — 정리 품질이 좋아요"},
    "e2b": {"name": "Gemma 4 E2B (Q4)", "repo": "ggml-org/gemma-4-E2B-it-GGUF", "file": "gemma-4-E2B-it-Q4_0.gguf",
            "size_gb": 2.8, "hint": "사양이 낮은 컴퓨터용 — 빠르지만 정리가 조금 단순해요"},
}

for d in (ENGINE, MODELS, CUDA, HF):
    d.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(HF))


# ---------- 상태 저장 ----------
def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(**kw):
    s = load_state()
    s.update(kw)
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    return s


# ---------- 컴퓨터 확인 ----------
def hardware():
    info = {"gpu": None, "vram_gb": 0, "nvidia": False, "ram_gb": 0, "vulkan": False, "cpu_threads": os.cpu_count()}
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=8, creationflags=NO_WINDOW).stdout.strip()
        if out:
            name, mem = out.splitlines()[0].rsplit(",", 1)
            info.update(gpu=name.strip(), vram_gb=round(int(mem) / 1024, 1), nvidia=True)
    except Exception:  # noqa: BLE001
        pass
    if not info["gpu"]:
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  "(Get-CimInstance Win32_VideoController | Select-Object -First 1 -ExpandProperty Name)"],
                                 capture_output=True, text=True, timeout=10, creationflags=NO_WINDOW).stdout.strip()
            info["gpu"] = out or None
        except Exception:  # noqa: BLE001
            pass

    class MS(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    try:
        m = MS()
        m.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        info["ram_gb"] = round(m.ullTotalPhys / 1024**3)
    except Exception:  # noqa: BLE001
        pass
    info["vulkan"] = (Path(os.environ.get("WINDIR", "C:/Windows")) / "System32" / "vulkan-1.dll").exists()
    return info


def recommend(hw=None):
    hw = hw or hardware()
    model = "e4b" if hw["vram_gb"] >= 6 or hw["ram_gb"] >= 16 else "e2b"
    whisper = "large-v3-turbo" if hw["nvidia"] else ("small" if hw["ram_gb"] < 16 else "medium")
    return {"model": model, "engine": "vulkan" if hw["vulkan"] else "cpu", "gpu_whisper": hw["nvidia"], "whisper_model": whisper}


def existing_models():
    """이미 내려받은 GGUF (LM Studio 등) — 다시 받지 않고 쓸 수 있어요."""
    found = []
    roots = [MODELS, Path.home() / ".lmstudio" / "models", Path.home() / ".cache" / "lm-studio" / "models"]
    for root in roots:
        if root.exists():
            for f in root.rglob("*.gguf"):
                n = f.name.lower()
                if "mmproj" in n or "mtp-" in n or f.stat().st_size < 5e8:
                    continue
                found.append({"path": str(f), "name": f.name, "size_gb": round(f.stat().st_size / 1e9, 1)})
    return found


# ---------- 내려받기 ----------
jobs = {}  # name -> {status, done, total, error}
_lock = threading.Lock()


def _set(name, **kw):
    with _lock:
        jobs.setdefault(name, {"status": "대기", "done": 0, "total": 0, "error": None}).update(kw)


def _download(url, dest: Path, name):
    """이어받기 지원 다운로드."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    have = tmp.stat().st_size if tmp.exists() else 0
    headers = dict(UA)
    if have:
        headers["Range"] = f"bytes={have}-"
    with requests.get(url, headers=headers, stream=True, timeout=60, allow_redirects=True) as r:
        if r.status_code == 416:  # 이미 다 받음
            tmp.rename(dest)
            return dest
        r.raise_for_status()
        if r.status_code != 206:
            have = 0
        total = have + int(r.headers.get("content-length", 0))
        _set(name, status="내려받는 중", total=total, done=have)
        with open(tmp, "ab" if have else "wb") as f:
            for chunk in r.iter_content(1024 * 1024):
                f.write(chunk)
                have += len(chunk)
                _set(name, done=have)
    tmp.replace(dest)
    return dest


def engine_path():
    for exe in ENGINE.rglob("llama-server.exe"):
        return exe
    return None


def install_engine(kind="vulkan"):
    name = "engine"
    try:
        _set(name, status="확인 중", error=None)
        # "latest"가 바이너리 없는 릴리스일 때가 있어서, 윈도우 빌드가 있는 가장 최근 릴리스를 골라요
        rels = requests.get("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15", headers=UA, timeout=30).json()
        key = f"bin-win-{kind}-x64.zip"
        rel, asset = next(((r, a) for r in rels for a in r.get("assets", [])
                           if a["name"].startswith("llama-") and a["name"].endswith(key)), (None, None))
        if not asset:
            raise RuntimeError(f"llama.cpp 윈도우 {kind} 빌드를 찾지 못했어요")
        z = BASE / asset["name"]
        _download(asset["browser_download_url"], z, name)
        _set(name, status="압축 푸는 중")
        shutil.rmtree(ENGINE, ignore_errors=True)
        ENGINE.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(z) as zf:
            zf.extractall(ENGINE)
        z.unlink(missing_ok=True)
        save_state(engine={"kind": kind, "version": rel["tag_name"]})
        _set(name, status="완료")
    except Exception as e:  # noqa: BLE001
        _set(name, status="실패", error=(str(e) or type(e).__name__)[:300])


def install_model(choice="e4b", existing_path=None):
    name = "model"
    try:
        _set(name, status="확인 중", error=None)
        if existing_path:
            p = Path(existing_path)
            if not p.exists():
                raise FileNotFoundError(existing_path)
            save_state(model={"path": str(p), "name": p.name})
            _set(name, status="완료", done=1, total=1)
            return
        spec = MODEL_CHOICES[choice]
        dest = MODELS / spec["file"]
        if not dest.exists():
            _download(f"https://huggingface.co/{spec['repo']}/resolve/main/{spec['file']}", dest, name)
        save_state(model={"path": str(dest), "name": spec["file"]})
        _set(name, status="완료")
    except Exception as e:  # noqa: BLE001
        _set(name, status="실패", error=(str(e) or type(e).__name__)[:300])


def install_cuda():
    """NVIDIA GPU 받아쓰기용 cuBLAS·cuDNN DLL을 PyPI 휠에서 꺼내요."""
    name = "cuda"
    try:
        _set(name, status="확인 중", error=None)
        pkgs = [("nvidia-cublas-cu12", None), ("nvidia-cudnn-cu12", "9.")]
        urls = []
        for pkg, prefix in pkgs:
            meta = requests.get(f"https://pypi.org/pypi/{pkg}/json", headers=UA, timeout=30).json()
            versions = [v for v in meta["releases"] if not prefix or v.startswith(prefix)]
            versions.sort(key=lambda v: [int(x) if x.isdigit() else 0 for x in v.split(".")])
            for v in reversed(versions):
                w = [f for f in meta["releases"][v] if f["filename"].endswith("win_amd64.whl")]
                if w:
                    urls.append((w[0]["url"], w[0]["filename"], w[0]["size"]))
                    break
        total = sum(u[2] for u in urls)
        done_before = 0
        for url, fn, size in urls:
            whl = BASE / fn
            if not whl.exists():
                _set(name, status="내려받는 중", total=total)
                _download_progress_offset(url, whl, name, done_before, total)
            done_before += size
            _set(name, status="압축 푸는 중")
            with zipfile.ZipFile(whl) as zf:
                for member in zf.namelist():
                    if member.lower().endswith(".dll") and "/bin/" in member:
                        (CUDA / Path(member).name).write_bytes(zf.read(member))
            whl.unlink(missing_ok=True)
        save_state(cuda=True)
        _set(name, status="완료", done=total, total=total)
    except Exception as e:  # noqa: BLE001
        _set(name, status="실패", error=(str(e) or type(e).__name__)[:300])


def _download_progress_offset(url, dest, name, offset, total):
    tmp = dest.with_suffix(".part")
    with requests.get(url, headers=UA, stream=True, timeout=60) as r:
        r.raise_for_status()
        got = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1024 * 1024):
                f.write(chunk)
                got += len(chunk)
                _set(name, done=offset + got, total=total)
    tmp.replace(dest)


def install_whisper(model_name):
    name = "whisper"
    try:
        _set(name, status="내려받는 중", error=None, done=0, total=0)
        from faster_whisper.utils import download_model

        download_model(model_name, cache_dir=str(HF))
        save_state(whisper=model_name)
        _set(name, status="완료", done=1, total=1)
    except Exception as e:  # noqa: BLE001
        _set(name, status="실패", error=(str(e) or type(e).__name__)[:300])


def run_setup(opts):
    """설치 마법사에서 고른 구성요소를 순서대로 준비해요 (백그라운드)."""
    def go():
        for k in ("engine", "model", "cuda", "whisper"):
            if opts.get(k):
                _set(k, status="대기", done=0, total=0, error=None)
        if opts.get("engine"):
            install_engine(opts.get("engine_kind", "vulkan"))
        if opts.get("model"):
            install_model(opts.get("model_choice", "e4b"), opts.get("existing_model"))
        if opts.get("cuda"):
            install_cuda()
        if opts.get("whisper"):
            install_whisper(opts.get("whisper_model", "small"))
        if jobs.get("engine", {}).get("status") != "실패" and jobs.get("model", {}).get("status") != "실패":
            restart_llm()
        save_state(setup_done=all(j["status"] == "완료" for j in jobs.values()))

    threading.Thread(target=go, daemon=True).start()


def ready():
    s = load_state()
    return bool(engine_path() and s.get("model") and Path(s["model"]["path"]).exists())


def status():
    s = load_state()
    return {
        "frozen": FROZEN, "base": str(BASE), "ready": ready(), "setup_done": s.get("setup_done", False),
        "engine": s.get("engine"), "model": s.get("model"), "cuda": s.get("cuda", False), "whisper": s.get("whisper"),
        "llm_running": llm_alive(), "jobs": jobs, "extension_dir": str(extension_dir() or ""),
    }


# ---------- 내장 LLM 엔진 실행 ----------
_proc = None


def llm_alive():
    try:
        return requests.get(f"http://127.0.0.1:{LLM_PORT}/health", timeout=1).status_code == 200
    except Exception:  # noqa: BLE001
        return False


def start_llm(ctx=16384):
    global _proc
    if llm_alive():
        return True
    exe, s = engine_path(), load_state()
    if not exe or not s.get("model"):
        return False
    log = open(BASE / "llm.log", "ab")
    args = [str(exe), "-m", s["model"]["path"], "--host", "127.0.0.1", "--port", str(LLM_PORT),
            "-c", str(ctx), "-ngl", "99", "--jinja", "--alias", "local", "--reasoning-budget", "0", "-np", "2"]
    _proc = subprocess.Popen(args, cwd=exe.parent, stdout=log, stderr=log, creationflags=NO_WINDOW)
    for _ in range(180):  # 모델 불러오기 최대 3분
        if _proc.poll() is not None:
            return False
        if llm_alive():
            warmup()
            return True
        time.sleep(1)
    return False


def warmup():
    """Vulkan 엔진은 첫 요청 때 GPU 셰이더를 만드느라 한참 걸려요 → 시작할 때 미리 한 번 돌려둬요."""
    try:
        prompt = "강의 요약 준비 " * 300  # 긴 입력 처리 경로까지 데워요
        requests.post(f"http://127.0.0.1:{LLM_PORT}/v1/chat/completions", timeout=300,
                      json={"model": "local", "messages": [{"role": "user", "content": prompt + "\n한 단어로 답해."}], "max_tokens": 4})
    except Exception:  # noqa: BLE001
        pass


def stop_llm():
    global _proc
    if _proc and _proc.poll() is None:
        _proc.terminate()
        try:
            _proc.wait(10)
        except Exception:  # noqa: BLE001
            _proc.kill()
    _proc = None


def restart_llm():
    stop_llm()
    return start_llm()


# ---------- 크롬 확장 ----------
def extension_dir():
    for p in (BASE / "extension", Path(sys.executable).parent / "extension", Path(__file__).resolve().parent.parent / "extension"):
        if (p / "manifest.json").exists():
            return p
    return None


def chrome_exe():
    for p in (Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
              Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
              Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe"):
        if p.exists():
            return p
    return None


def open_extension_install():
    """크롬 확장 페이지를 열고 확장 폴더 경로를 클립보드에 넣어요 (크롬 정책상 로드는 사용자가 눌러야 해요)."""
    ext = extension_dir()
    if not ext:
        return {"ok": False, "error": "확장 폴더를 찾지 못했어요"}
    subprocess.run(["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value '{ext}'"], creationflags=NO_WINDOW, timeout=10)
    chrome = chrome_exe()
    if chrome:
        subprocess.Popen([str(chrome), "chrome://extensions/"])
    return {"ok": True, "path": str(ext), "chrome": bool(chrome)}
