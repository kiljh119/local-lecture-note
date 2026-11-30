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
        # NVIDIA가 아니면(AMD·인텔): 드라이버 레지스트리에서 이름과 실제 VRAM(64비트 값)을 읽어요
        try:
            ps = ("Get-ItemProperty 'HKLM:\\SYSTEM\\ControlSet001\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}\\0*' "
                  "-ErrorAction SilentlyContinue | Where-Object { $_.DriverDesc } | "
                  "ForEach-Object { '{0}|{1}' -f $_.DriverDesc, $_.'HardwareInformation.qwMemorySize' }")
            out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=12,
                                 creationflags=NO_WINDOW).stdout
            gpus = []
            for ln in out.splitlines():
                if "|" in ln:
                    name, mem = ln.rsplit("|", 1)
                    try:
                        gb = round(int(mem) / 1024**3, 1)
                    except ValueError:
                        gb = 0
                    if "basic display" not in name.lower() and "remote" not in name.lower():
                        gpus.append((gb, name.strip()))
            if gpus:
                gb, name = max(gpus)  # VRAM이 가장 큰 쪽 (외장 우선)
                info.update(gpu=name, vram_gb=gb)
        except Exception:  # noqa: BLE001
            pass
    g = (info["gpu"] or "").lower()
    info["vendor"] = "nvidia" if info["nvidia"] else "amd" if ("radeon" in g or "amd" in g) else "intel" if ("intel" in g or "arc" in g) else "unknown"
    # 내장 그래픽: 전용 VRAM이 작거나 이름에 RX/Arc 같은 외장 표시가 없음
    info["integrated"] = (not info["nvidia"]) and (info["vram_gb"] < 2 or (info["vendor"] == "amd" and not any(k in g for k in ("rx ", "rx", "pro w", "vega 56", "vega 64", "radeon vii"))) or (info["vendor"] == "intel" and "arc" not in g))
    try:  # AVX2 (llama.cpp·받아쓰기 CPU 속도에 필요)
        info["avx2"] = bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))
    except Exception:  # noqa: BLE001
        info["avx2"] = True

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
    """사양에 맞춘 추천. AMD·인텔도 AI 엔진은 Vulkan으로 GPU를 쓰고, 받아쓰기는 CPU로 해요(GPU 가속은 NVIDIA만)."""
    hw = hw or hardware()
    gpu_ok = hw["vulkan"] and not hw.get("integrated") and hw["vram_gb"] >= 4
    # 큰 모델(E4B)은 VRAM 6GB 이상 외장 GPU이거나, GPU가 약해도 RAM이 넉넉(24GB+)할 때만
    model = "e4b" if (gpu_ok and hw["vram_gb"] >= 6) or (hw["ram_gb"] >= 24 and not hw.get("integrated")) else "e2b"
    threads = hw.get("cpu_threads") or 4
    if hw["nvidia"]:
        whisper = "large-v3-turbo"
    else:  # CPU 받아쓰기: turbo는 디코더가 얇아서 CPU에서도 medium보다 빨라요
        whisper = "large-v3-turbo" if threads >= 12 and hw["ram_gb"] >= 16 else ("small" if threads < 8 or hw["ram_gb"] < 12 else "medium")
    return {"model": model, "engine": "vulkan" if hw["vulkan"] else "cpu", "gpu_whisper": hw["nvidia"], "whisper_model": whisper,
            "tier": tier(hw), "warnings": warnings(hw)}


def tier(hw):
    """대략적인 등급 (강의 1시간 처리 시간 추정은 README 참고)."""
    if hw["nvidia"] and hw["vram_gb"] >= 6 and hw["ram_gb"] >= 16:
        return {"name": "쾌적", "desc": "NVIDIA GPU로 받아쓰기·정리 모두 빨라요 (1시간 강의 약 10분 안팎)"}
    if hw["vulkan"] and not hw.get("integrated") and hw["vram_gb"] >= 6 and hw["ram_gb"] >= 16:
        return {"name": "권장", "desc": "정리는 GPU로 빠르고, 받아쓰기는 CPU라 조금 걸려요 (1시간 강의 약 20~40분)"}
    if hw["ram_gb"] >= 8:
        return {"name": "최소", "desc": "CPU 위주로 처리해서 느려요 (1시간 강의 약 40분~1시간 이상). 작은 모델을 추천해요"}
    return {"name": "부족", "desc": "메모리가 8GB 미만이라 제대로 동작하지 않을 수 있어요"}


def warnings(hw):
    w = []
    if hw["ram_gb"] and hw["ram_gb"] < 8:
        w.append("메모리(RAM)가 8GB보다 적어요. 다른 프로그램을 닫고 작은 모델(E2B, small)을 쓰세요.")
    if not hw.get("avx2", True):
        w.append("CPU가 AVX2를 지원하지 않아 매우 느리거나 실행되지 않을 수 있어요 (2013년 이전 CPU).")
    if not hw["vulkan"]:
        w.append("Vulkan 그래픽 드라이버가 없어 AI 엔진이 CPU로만 동작해요. 그래픽 드라이버를 최신으로 업데이트해 보세요.")
    if hw.get("integrated"):
        w.append("내장 그래픽이라 GPU 가속 효과가 작아요. 작은 모델(E2B)을 추천해요.")
    if hw.get("vendor") in ("amd", "intel") and not hw.get("integrated"):
        w.append(f"{'AMD' if hw['vendor'] == 'amd' else '인텔'} 그래픽카드: 정리(AI)는 GPU로, 받아쓰기는 CPU로 해요. 받아쓰기 GPU 가속은 NVIDIA에서만 돼요.")
    return w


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


def _installed(k, opts):
    """이미 받아 둔 구성요소면 True (다시 시도할 때 성공한 건 또 받지 않게)."""
    s = load_state()
    if k == "engine":
        return bool(engine_path() and s.get("engine"))
    if k == "model":
        m = s.get("model") or {}
        if not m.get("path") or not Path(m["path"]).exists():
            return False
        want = opts.get("existing_model") or str(MODELS / MODEL_CHOICES.get(opts.get("model_choice", "e4b"), {}).get("file", ""))
        return Path(m["path"]) == Path(want)
    if k == "cuda":
        return bool(s.get("cuda")) and any(CUDA.glob("cudnn*.dll")) and any(CUDA.glob("cublas*.dll"))
    if k == "whisper":
        return s.get("whisper") == opts.get("whisper_model", "small") and any(HF.glob(f"*{s.get('whisper')}*"))
    return False


_setup_running = threading.Lock()


def run_setup(opts):
    """설치 마법사에서 고른 구성요소를 순서대로 준비해요 (백그라운드).
    이미 받은 건 건너뛰고, 진행 중에 또 누르면 무시해요 (같은 파일을 두 번 받지 않게)."""
    if not _setup_running.acquire(blocking=False):
        return {"started": False, "reason": "이미 준비하는 중이에요"}

    def go():
        try:
            todo = []
            for k in ("engine", "model", "cuda", "whisper"):
                if not opts.get(k):
                    continue
                if _installed(k, opts):
                    _set(k, status="완료", error=None, done=1, total=1)
                else:
                    _set(k, status="대기", done=0, total=0, error=None)
                    todo.append(k)
            if "engine" in todo:
                install_engine(opts.get("engine_kind", "vulkan"))
            if "model" in todo:
                install_model(opts.get("model_choice", "e4b"), opts.get("existing_model"))
            if "cuda" in todo:
                install_cuda()
            if "whisper" in todo:
                install_whisper(opts.get("whisper_model", "small"))
            if jobs.get("engine", {}).get("status") != "실패" and jobs.get("model", {}).get("status") != "실패":
                if {"engine", "model"} & set(todo) or not llm_alive():
                    restart_llm()
            save_state(setup_done=all(j["status"] == "완료" for j in jobs.values()))
        finally:
            _setup_running.release()

    threading.Thread(target=go, daemon=True).start()
    return {"started": True}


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


_start_lock = threading.Lock()


def _port_busy():
    """누군가 AI 엔진 포트를 이미 쓰고 있나 (모델을 불러오는 중이라 아직 응답이 없어도)."""
    import socket

    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", LLM_PORT)) == 0


def start_llm(ctx=16384):
    """AI 엔진은 하나만: 이미 떠 있거나 켜지는 중이면 새로 띄우지 않고 기다려요."""
    with _start_lock:
        return _start_llm(ctx)


def _start_llm(ctx):
    global _proc
    if llm_alive():
        return True
    if _proc and _proc.poll() is None or _port_busy():  # 이 프로그램이나 다른 곳에서 켜는 중 → 기다리기
        for _ in range(180):
            if llm_alive():
                return True
            if not _port_busy() and not (_proc and _proc.poll() is None):
                break  # 켜다가 꺼졌으면 새로 띄워요
            time.sleep(1)
        else:
            return False
        if llm_alive():
            return True
    exe, s = engine_path(), load_state()
    if not exe or not s.get("model"):
        return False
    log = open(BASE / "llm.log", "ab")
    args = [str(exe), "-m", s["model"]["path"], "--host", "127.0.0.1", "--port", str(LLM_PORT),
            "-c", str(ctx), "--jinja", "--alias", "local", "--reasoning-budget", "0", "-np", "2",
            # GPU 층 수는 엔진이 VRAM에 맞춰 자동 결정(--fit). VRAM 작은 AMD·내장 그래픽도 나머지는 RAM으로 돌려요.
            # NVIDIA는 받아쓰기(Whisper)도 GPU를 쓰니 여유를 더 남겨요.
            "-fitt", "1536" if shutil.which("nvidia-smi") else "512"]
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
    if _port_busy():  # 예전에 남아 있던 엔진(다른 실행이 띄운 것)까지 정리해야 새 모델로 바뀌어요
        subprocess.run(["taskkill", "/F", "/IM", "llama-server.exe"], capture_output=True, creationflags=NO_WINDOW)
        for _ in range(20):
            if not _port_busy():
                break
            time.sleep(0.5)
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


def copy_text(text):
    """클립보드에 글자 넣기 (따옴표가 있어도 안전하게)."""
    safe = str(text).replace("'", "''")
    subprocess.run(["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Value '{safe}'"], creationflags=NO_WINDOW, timeout=10)


def open_chrome_extensions_step():
    """1단계: 'chrome://extensions' 주소를 복사하고 크롬을 열어요.
    (크롬은 보안 정책상 바깥 프로그램이 chrome:// 페이지를 직접 열 수 없어서, 주소창에 붙여넣어야 해요)"""
    copy_text("chrome://extensions")
    chrome = chrome_exe()
    if chrome:
        subprocess.Popen([str(chrome)])
    return {"ok": True, "chrome": bool(chrome)}


def copy_extension_path():
    """2단계: 확장 폴더 경로 복사 ('압축해제된 확장 프로그램 로드' 창에 붙여넣기)."""
    ext = extension_dir()
    if not ext:
        return {"ok": False, "error": "확장 폴더를 찾지 못했어요"}
    copy_text(ext)
    return {"ok": True, "path": str(ext)}


def open_extension_install():
    """(예전 이름) 경로 복사 + 크롬 열기."""
    r = copy_extension_path()
    chrome = chrome_exe()
    if chrome:
        subprocess.Popen([str(chrome)])
    return r | {"chrome": bool(chrome)}
