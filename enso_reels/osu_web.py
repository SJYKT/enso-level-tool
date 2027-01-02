"""osu! 누리집에서 플레이한 계정의 프로필과 그 맵의 페이지를 받아 녹화와 같이 둔다. 누구나 보는 페이지를 로그인 없이 한 번씩만 읽는다.

누구인지와 어느 맵인지는 tosu 가 알려 준다. 못 받으면 tosu 와 맵 파일에서 알게 된 것만으로 카드를 그린다."""
from __future__ import annotations

import gzip
import html
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
from urllib.parse import quote, urljoin, urlsplit

from .play import OSU, Play

SITE = "https://osu.ppy.sh"
AGENT = "Mozilla/5.0 (compatible; reel-maker/1.0)"
MODES = ("osu", "taiko", "fruits", "mania")
TIMEOUT, MOST = 8, 12_000_000           # 한 번에 기다리는 시간(초), 받는 크기
AGAIN = 60                              # 못 받았으면 이만큼(초) 지나야 저절로 다시 받는다
COUNTRIES = {"KR": "South Korea", "JP": "Japan", "ID": "Indonesia", "US": "United States"}      # 누리집을 못 읽었을 때

_guard = threading.Lock()
_turns: dict[str, threading.Lock] = {}
_failed: dict[str, tuple[float, list[str]]] = {}       # 녹화 폴더 → 못 받은 때와 까닭


# ------------------------------------------------------------ 받기
class _Same(urllib.request.HTTPRedirectHandler):
    """ppy.sh 밖으로 보내는 주소는 따라가지 않는다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, newurl) if _ours(newurl) else None


def _ours(url: str) -> bool:
    u = urlsplit(url)
    return u.scheme == "https" and (u.hostname or "").endswith("ppy.sh") and (u.hostname or "").removesuffix("ppy.sh")[-1:] in ("", ".")


def get(url: str) -> bytes:
    if not _ours(url):
        raise OSError(f"모르는 주소: {url[:80]}")
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip", "Accept-Language": "en"})
    with urllib.request.build_opener(_Same).open(req, timeout=TIMEOUT) as r:
        data = r.read(MOST + 1)
        if len(data) > MOST:
            raise OSError("너무 큰 파일")
        return gzip.decompress(data) if r.headers.get("Content-Encoding") == "gzip" else data


def _keep_picture(url, folder: str, name: str, size: int) -> str:
    """사진을 받아 size 안에 들어가게 줄여 둔다. 파일 이름을 돌려준다 (못 받으면 "")."""
    from PIL import Image
    if not isinstance(url, str) or not url:
        return ""
    try:
        img = Image.open(BytesIO(get(urljoin(SITE, url))))
        img.draft("RGB", (size, size))
        img = img.convert("RGBA") if "A" in img.getbands() or "transparency" in img.info else img.convert("RGB")
        img.thumbnail((size, size))
        name += ".png" if img.mode == "RGBA" else ".jpg"
        img.save(os.path.join(folder, name), quality=93)
    except (OSError, ValueError, Image.DecompressionBombError):
        return ""
    return name


# ------------------------------------------------------------ 읽기
def _num(x, kind=float):
    return kind(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def read_profile(page: str) -> dict:
    """프로필 페이지에 들어 있는 값 → 카드에 쓸 것. 사진은 주소 그대로 (avatar_url, cover_url)."""
    m = next((m for m in re.finditer(r'data-initial-data="([^"]*)"', page) if "&quot;user&quot;" in m[1]), None)
    if m is None:
        raise ValueError("프로필 페이지의 모양이 달라짐")
    u = json.loads(html.unescape(m[1]))["user"]
    s = u.get("statistics") or {}
    level, grades = s.get("level") or {}, s.get("grade_counts") or {}
    pools = [x for x in u.get("matchmaking_stats") or [] if (x.get("pool") or {}).get("active") and x.get("rank")]
    best = min(pools, key=lambda x: x["rank"], default=None)
    out = {
        "id": u["id"], "name": u["username"], "country": u.get("country_code") or (u.get("country") or {}).get("code") or "",
        "country_name": (u.get("country") or {}).get("name") or "", "hue": _num(u.get("profile_hue"), int),
        "supporter": bool(u.get("is_supporter")), "rank": _num(s.get("global_rank"), int), "percent": _num(s.get("global_rank_percent")),
        "country_rank": _num(s.get("country_rank"), int), "pp": _num(s.get("pp")), "score": _num(s.get("ranked_score"), int),
        "acc": _num(s.get("hit_accuracy")) or (_num(s.get("accuracy")) or 0) * 100 or None, "plays": _num(s.get("play_count"), int),
        "total": _num(s.get("total_score"), int), "hits": _num(s.get("total_hits"), int), "combo": _num(s.get("maximum_combo"), int),
        "replays": _num(s.get("replays_watched_by_others"), int), "seconds": _num(s.get("play_time"), int),
        "level": _num(level.get("current"), int), "progress": _num(level.get("progress")),
        "grades": [int(grades.get(k) or 0) for k in ("ssh", "ss", "sh", "s", "a")] if grades else [],
        "medals": len(u["user_achievements"]) if isinstance(u.get("user_achievements"), list) else None,
        "history": [int(r) for r in (u.get("rank_history") or {}).get("data") or [] if isinstance(r, (int, float))],
        "daily": _num((u.get("daily_challenge_user_stats") or {}).get("playcount"), int),
        "ranked_play": {"rank": best["rank"], "rating": best.get("rating") or 0, "provisional": bool(best.get("is_rating_provisional"))}
        if best else {}, "followers": _num(u.get("follower_count"), int), "mapping": _num(u.get("mapping_follower_count"), int),
        "avatar_url": u.get("avatar_url") or "", "cover_url": u.get("cover_url") or (u.get("cover") or {}).get("url") or ""}
    return {k: v for k, v in out.items() if v is not None}


def read_map(page: str, map_id: int, mode: str, name: str = "") -> dict:
    """비트맵 페이지에 들어 있는 값 → 카드에 쓸 것. 그 난이도를 못 찾으면 name 이 같은 것."""
    m = re.search(r'<script id="json-beatmapset"[^>]*>(.*?)</script>', page, re.S)
    if m is None:
        raise ValueError("비트맵 페이지의 모양이 달라짐")
    s = json.loads(m[1])
    maps = [*(s.get("beatmaps") or []), *(s.get("converts") or [])]
    mine = [b for b in maps if b.get("mode") == mode]
    b = next((b for b in mine if b.get("id") == map_id), None) or next((b for b in mine if b.get("version") == name), None) or {}
    user = s.get("user") or {}
    ratings = [int(x) for x in s.get("ratings") or []][1:]          # 맨 앞은 0점짜리라 누리집도 안 쓴다
    out = {
        "set": s["id"], "id": b.get("id") or map_id, "mode": mode, "creator": s.get("creator") or user.get("username") or "",
        "owners": [o["username"] for o in b.get("owners") or [] if o.get("username")]
        if any(o.get("id") != s.get("user_id") for o in b.get("owners") or []) else [],
        "plays": _num(s.get("play_count"), int), "likes": _num(s.get("favourite_count"), int), "status": b.get("status") or s.get("status") or "",
        "submitted": s.get("submitted_date") or "", "video": bool(s.get("video")), "storyboard": bool(s.get("storyboard")),
        ("ranked" if (_num(s.get("ranked")) or 0) > 0 else "updated"):
            (s.get("ranked_date") if (_num(s.get("ranked")) or 0) > 0 else s.get("last_updated")) or "",
        "ratings": ratings if s.get("is_scoreable", True) else [], "rating": _num(s.get("rating")),
        "stars": _num(b.get("difficulty_rating")), "cs": _num(b.get("cs")), "hp": _num(b.get("drain")), "od": _num(b.get("accuracy")),
        "ar": _num(b.get("ar")), "circles": _num(b.get("count_circles"), int), "sliders": _num(b.get("count_sliders"), int),
        "length": _num(b.get("total_length")), "bpm": _num(b.get("bpm")), "avatar_url": user.get("avatar_url") or "",
        "diffs": sorted(({"id": x.get("id"), "stars": _num(x.get("difficulty_rating")) or 0, "mode": mode} for x in mine),
                        key=lambda x: x["stars"])}
    return {k: v for k, v in out.items() if v is not None}


def of_tosu(profile: dict | None) -> dict:
    """tosu 가 알려 준 계정. 로그인하지 않았으면 빈 것."""
    p = profile or {}
    if not p.get("id") or int(p["id"]) <= 0 or not p.get("name"):
        return {}
    level = float(p.get("level") or 0)
    out = {"id": int(p["id"]), "name": p["name"], "country": (p.get("countryCode") or {}).get("name") or "", "rank": p.get("globalRank") or None,
           "pp": p.get("pp"), "acc": p.get("accuracy"), "plays": p.get("playCount"), "score": p.get("rankedScore"),
           "level": int(level) or None, "progress": round(level % 1 * 100)}
    out["country_name"] = COUNTRIES.get(out["country"], "")
    return {k: v for k, v in out.items() if v is not None and v != ""}


# ------------------------------------------------------------ 녹화 하나에 필요한 것
def missing(play: Play) -> tuple[bool, bool]:
    """아직 누리집에서 안 받은 것: (프로필, 맵)."""
    return play.player.get("from") != "web", bool(play.chart.get("set")) and "set" not in play.page


def adopt(play: Play) -> None:
    """같은 녹화를 다른 창이 먼저 받아 적어 두었으면 그것을 쓴다."""
    try:
        saved = Play.load(play.dir)
    except (OSError, ValueError, TypeError):
        return
    if saved.player.get("from") == "web" and saved.player.get("at", "") > play.player.get("at", ""):
        play.player = saved.player
    if "set" in saved.page and saved.page.get("at", "") > play.page.get("at", ""):
        play.page = saved.page


def complete(play: Play, user: dict | None = None, again: bool = False) -> list[str]:
    """모자란 것을 받아 play 에 적고 저장한다. 같은 녹화를 둘이 부탁하면 뒤의 것은 앞의 것이 끝나기를 기다린다.
    user = 누가 쳤는지 모르는 녹화에 쓸 계정 (id 나 name). again = 받아 둔 것도 다시. 못 받은 까닭들을 돌려준다."""
    with _guard:
        turn = _turns.setdefault(play.dir, threading.Lock())
    with turn:
        adopt(play)
        want = (True, bool(play.chart.get("set"))) if again else missing(play)
        known = {**(user or {}), **{k: v for k, v in play.player.items() if k in ("id", "name")}} if not (again and user) else user
        who = str(known.get("id") or "") or (f"@{known['name']}" if known.get("name") else "")
        jobs = [fn for need, fn in ((want[0] and who, lambda: _profile(play, who)), (want[1], lambda: _map(play))) if need]
        if not jobs or play.game != OSU:
            return []
        when, errors = _failed.get(play.dir, (-math.inf, []))
        if not again and time.monotonic() - when < AGAIN:
            return errors
        errors = []
        with ThreadPoolExecutor(2) as pool:
            for job in [pool.submit(fn) for fn in jobs]:
                try:
                    job.result()
                except urllib.error.HTTPError as e:
                    errors.append(f"{urlsplit(e.url).path} → {e.code}")
                except (OSError, ValueError, KeyError, TypeError) as e:
                    errors.append(f"{type(e).__name__}: {e}"[:200])
        if errors:
            _failed[play.dir] = time.monotonic(), errors
        if len(errors) < len(jobs) and os.path.isdir(play.dir):
            play.save()
        return errors


def _mode(play: Play) -> str:
    mode = play.chart.get("mode")
    return MODES[mode] if isinstance(mode, int) and 0 <= mode < 4 else "osu"


def _profile(play: Play, who: str) -> None:
    got = read_profile(get(f"{SITE}/users/{quote(who, safe='@')}/{_mode(play)}").decode("utf-8", "replace"))
    got |= {"avatar": _keep_picture(got.pop("avatar_url"), play.dir, "avatar", 400),
            "cover": _keep_picture(got.pop("cover_url"), play.dir, "banner", 2200),
            "from": "web", "at": datetime.now().isoformat()}
    play.player = got


def _map(play: Play) -> None:
    c = play.chart
    got = read_map(get(f"{SITE}/beatmapsets/{int(c['set'])}").decode("utf-8", "replace"), int(c.get("id") or 0), _mode(play), c.get("diff") or "")
    got |= {"avatar": _keep_picture(got.pop("avatar_url"), play.dir, "mapper", 200), "at": datetime.now().isoformat()}
    play.page = got


def card(play: Play) -> dict:
    """비트맵 카드에 보일 것: 누리집의 값 위에, 이 판에서 실제로 친 값(모드, 배속)을 얹는다."""
    c, rate = play.chart, play.rate or 1.0
    out = {**(c.get("stats") or {}), **play.page}
    out |= {"title": play.title, "artist": (c.get("source") or "").strip(), "diff": play.diff_name, "mods": play.more.strip(), "mode": _mode(play)}
    out["creator"] = out.get("creator") or (c.get("mapper") or "").strip()
    out.setdefault("set", c.get("set") or 0)
    out.setdefault("id", c.get("id") or 0)
    if play.more or rate != 1 or not play.page.get("stars"):    # 모드를 켰으면 게임에서 본 값 (osu_data 가 모드를 넣어 적어 둔 것)
        out |= {**(c.get("stats") or {}), "stars": float(c.get("stars") or 0) or out.get("stars") or 0}
    else:
        out["stars"] = int(play.page["stars"] * 100 + 1e-6) / 100       # 게임도 누리집도 둘째 자리에서 자른다
    bpm = float(c.get("bpm") or 0) * rate
    if bpm > 0:
        out["bpm"] = round(bpm)
    if play.page.get("length"):
        out["length"] = play.page["length"] / rate
    elif float(c.get("length") or 0) > 0:
        out["length"] = float(c["length"])
    return out
