"""학교 LMS 강의 영상 주소 찾기.

고려대 LMS(Canvas + LearningX)는 강의 영상을 Commons 서버(kucom.korea.ac.kr)에 올려요.
콘텐츠 ID만 있으면 content.php 메타데이터에서 실제 mp4 주소를 알 수 있어요.
콘텐츠 ID는 크롬 확장(extension/)이 LMS 페이지에서 찾아 보내줘요.
"""
import re
import xml.etree.ElementTree as ET

import requests

COMMONS_HOSTS = {"kucom.korea.ac.kr": "https://kucom.korea.ac.kr"}
# 영상 CDN은 학교 플레이어에서 온 요청(Referer)만 허용해요
CDN_REFERERS = {"korea-cms-object.cdn.gov-ntruss.com": "https://kucom.korea.ac.kr/", "kucom.korea.ac.kr": "https://kucom.korea.ac.kr/"}


def referer_for(url: str):
    m = re.match(r"https?://([^/]+)/", url)
    return CDN_REFERERS.get(m.group(1)) if m else None


def source_key(url: str):
    """중복 확인용 키: yt:<영상ID> 또는 kucom:<콘텐츠ID>."""
    m = re.search(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/)|youtu\.be/)([\w-]{11})", url or "")
    if m:
        return f"yt:{m.group(1)}"
    c = parse_commons_url(url or "")
    if c:
        return f"kucom:{c[1]}"
    return None


def is_lms_page(url: str):
    """고려대 LMS(Canvas) 강의 페이지: https://mylms.korea.ac.kr/courses/<과목>/modules/items/<항목> 등."""
    return bool(re.match(r"https?://(?:mylms|lms)\.korea\.ac\.kr/courses/\d+", url or ""))


def parse_commons_url(url: str):
    """https://kucom.korea.ac.kr/em/<id> 같은 링크에서 (host, content_id)."""
    m = re.search(r"https?://([^/]+)/(?:em|viewer/[^?]*?)/?([0-9a-f]{10,})", url)
    if m and m.group(1) in COMMONS_HOSTS:
        return m.group(1), m.group(2)
    m = re.search(r"content_id=([0-9a-f]{10,})", url)
    host = re.search(r"https?://([^/]+)/", url)
    if m and host and host.group(1) in COMMONS_HOSTS:
        return host.group(1), m.group(1)
    return None


def commons_media(host: str, content_id: str):
    """콘텐츠 메타데이터 → {title, duration, media_urls[]}"""
    base = COMMONS_HOSTS[host]
    r = requests.get(
        f"{base}/viewer/ssplayer/uniplayer_support/content.php", params={"content_id": content_id}, timeout=20
    )
    r.raise_for_status()
    root = ET.fromstring(r.content)
    title = (root.findtext(".//content_metadata/title") or content_id).strip()
    duration = float(root.findtext(".//content_duration") or 0)
    tmpl = None
    for mu in root.iter("media_uri"):
        if mu.get("method") == "progressive":
            tmpl = mu.text.strip()
            break
    files = [m.text.strip() for m in root.iter("main_media") if m.text]
    if not tmpl or not files:
        raise ValueError("영상 파일 주소를 찾지 못했어요 (지원하지 않는 콘텐츠 형식일 수 있어요)")
    return {
        "title": title,
        "duration": duration,
        "media_urls": [tmpl.replace("[MEDIA_FILE]", f) for f in files],
    }
