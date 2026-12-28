#!/usr/bin/env python3
"""Red Acorn outlier finder.

Weekly: scrape recent posts of every active creator on the watchlist
(ScrapeCreators API), score each post against that creator's own median and
follower count, and write a run file the weekly Claude review turns into a
report. Monthly (or when the watchlist is short): search TikTok for the niche
keywords, keep small accounts whose posts broke out, and add them as
candidates. Standard library only.
"""
import datetime as dt
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
WATCHLIST = os.path.join(HERE, "watchlist.json")
STATE = os.path.join(HERE, "state.json")
RUNS = os.path.join(HERE, "runs")
API = "https://api.scrapecreators.com"
KEY = os.environ.get("SCRAPECREATORS_API_KEY", "")
BUDGET = int(os.environ.get("CREDIT_BUDGET", "120"))
FORCE_DISCOVERY = os.environ.get("FORCE_DISCOVERY", "") == "1"
DEBUG_DIR = os.environ.get("DEBUG_DIR", "")

calls = 0
errors = []


def api(path, **params):
    global calls
    if calls >= BUDGET:
        raise RuntimeError("credit budget reached")
    calls += 1
    url = f"{API}{path}?{urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})}"
    req = urllib.request.Request(url, headers={"x-api-key": KEY, "accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data = json.load(r)
            if DEBUG_DIR:
                os.makedirs(DEBUG_DIR, exist_ok=True)
                name = (path.strip("/").replace("/", "_") + "_" + "_".join(str(v) for v in params.values()))[:120]
                with open(os.path.join(DEBUG_DIR, name + ".json"), "w") as f:
                    json.dump(data, f)
            return data
        except urllib.error.HTTPError as e:
            body = e.read()[:300].decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            errors.append(f"{path} {params}: HTTP {e.code} {body}")
            return None
        except Exception as e:  # network
            if attempt < 2:
                time.sleep(5)
                continue
            errors.append(f"{path} {params}: {e}")
            return None


def find(obj, *keys, depth=0):
    """First value under any of `keys`, searched breadth-first in nested dicts."""
    if depth > 4 or not isinstance(obj, (dict, list)):
        return None
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and obj[k] not in (None, ""):
                return obj[k]
        children = list(obj.values())
    else:
        children = obj[:3]
    for v in children:
        if isinstance(v, (dict, list)):
            got = find(v, *keys, depth=depth + 1)
            if got not in (None, ""):
                return got
    return None


def num(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def first_list(obj, *keys):
    for k in keys:
        v = obj.get(k) if isinstance(obj, dict) else None
        if isinstance(v, list):
            return v
        if isinstance(v, dict):
            inner = first_list(v, *keys)
            if inner:
                return inner
    if isinstance(obj, dict):
        for v in obj.values():
            if isinstance(v, dict):
                inner = first_list(v, *keys)
                if inner:
                    return inner
    return []


# ---------- TikTok ----------

def tt_post(a, handle=None):
    st = a.get("statistics") or a.get("stats") or {}
    pid = str(a.get("aweme_id") or a.get("id") or "")
    author = a.get("author") or {}
    h = handle or author.get("unique_id") or author.get("uniqueId")
    is_photo = bool(a.get("image_post_info") or a.get("imagePost"))
    images = a.get("image_post_info", {}).get("images") or (a.get("imagePost") or {}).get("images") or []
    cover = find(a.get("image_post_info") or {}, "url_list") or find(a.get("video") or {}, "url_list")
    return {
        "platform": "tiktok",
        "id": pid,
        "handle": h,
        "url": f"https://www.tiktok.com/@{h}/{'photo' if is_photo else 'video'}/{pid}",
        "posted": dt.datetime.utcfromtimestamp(num(a.get("create_time") or a.get("createTime")) or 0).date().isoformat(),
        "format": f"photo carousel ({len(images)} slides)" if is_photo else "video",
        "caption": (a.get("desc") or "")[:600],
        "views": num(st.get("play_count") or st.get("playCount")),
        "likes": num(st.get("digg_count") or st.get("diggCount")),
        "comments": num(st.get("comment_count") or st.get("commentCount")),
        "shares": num(st.get("share_count") or st.get("shareCount")),
        "saves": num(st.get("collect_count") or st.get("collectCount")),
        "cover": cover[0] if isinstance(cover, list) and cover else None,
        "author_followers": num(author.get("follower_count") or author.get("followerCount")),
    }


def tt_creator(handle):
    prof = api("/v1/tiktok/profile", handle=handle)
    followers = num(find(prof, "followerCount", "follower_count")) if prof else None
    vids = api("/v3/tiktok/profile/videos", handle=handle)
    items = first_list(vids or {}, "aweme_list", "videos", "items", "data")
    return followers, [tt_post(a, handle) for a in items if isinstance(a, dict)]


# ---------- Instagram ----------

def ig_post(p, handle):
    code = p.get("code") or p.get("shortcode")
    mt = num(p.get("media_type"))
    product = p.get("product_type") or ""
    if mt == 8 or p.get("carousel_media_count"):
        fmt = f"carousel ({p.get('carousel_media_count') or len(p.get('carousel_media') or [])} slides)"
    elif product == "clips" or mt == 2:
        fmt = "reel"
    else:
        fmt = "single image"
    cap = p.get("caption")
    cap = cap.get("text") if isinstance(cap, dict) else (cap or "")
    cover = find(p, "url")
    return {
        "platform": "instagram",
        "id": str(p.get("pk") or p.get("id") or code),
        "handle": handle,
        "url": f"https://www.instagram.com/p/{code}/" if code else None,
        "posted": dt.datetime.utcfromtimestamp(num(p.get("taken_at")) or 0).date().isoformat(),
        "format": fmt,
        "caption": (cap or "")[:600],
        "views": num(p.get("play_count") or p.get("ig_play_count") or p.get("view_count")),
        "likes": num(p.get("like_count")),
        "comments": num(p.get("comment_count")),
        "shares": num(p.get("reshare_count")),
        "saves": None,
        "cover": cover if isinstance(cover, str) else None,
    }


def ig_creator(handle):
    prof = api("/v1/instagram/profile", handle=handle)
    followers = None
    if prof:
        f = find(prof, "edge_followed_by", "follower_count")
        followers = num(f.get("count")) if isinstance(f, dict) else num(f)
    posts = api("/v2/instagram/user/posts", handle=handle)
    items = first_list(posts or {}, "items", "posts", "data")
    return followers, [ig_post(p.get("node", p), handle) for p in items if isinstance(p, dict)]


# ---------- scoring ----------

def metric(p):
    """Views when the platform gives them, else weighted engagement."""
    if p["views"]:
        return p["views"], "views"
    eng = (p["likes"] or 0) + 3 * (p["comments"] or 0) + 2 * (p["shares"] or 0)
    return eng, "engagement"


def score_creator(c, followers, posts, today):
    out = []
    by_kind = {}
    for p in posts:
        m, kind = metric(p)
        p["metric"], p["metric_kind"] = m, kind
        by_kind.setdefault(kind, []).append(m)
    for p in posts:
        vals = by_kind[p["metric_kind"]]
        med = statistics.median(vals) if vals else 0
        p["creator_median"] = med
        p["x_median"] = round(p["metric"] / med, 2) if med else None
        p["views_per_follower"] = round(p["views"] / followers, 2) if (p["views"] and followers) else None
        p["followers"] = followers
        age = (today - dt.date.fromisoformat(p["posted"])).days
        p["age_days"] = age
        out.append(p)
    return out


def is_outlier(p):
    if p["age_days"] > 35 or p["age_days"] < 2:
        return False
    if (p["x_median"] or 0) >= 3 and p["metric"] >= 1000:
        return True
    if (p["views_per_follower"] or 0) >= 3 and (p["views"] or 0) >= 10000:
        return True
    return False


# ---------- main ----------

def main():
    if not KEY:
        sys.exit("SCRAPECREATORS_API_KEY is not set")
    wl = json.load(open(WATCHLIST))
    state = json.load(open(STATE)) if os.path.exists(STATE) else {"seen": [], "last_discovery": None}
    today = dt.date.today()
    year, week, _ = today.isocalendar()
    run = {"week": f"{year}-w{week:02d}", "date": today.isoformat(), "creators": [], "outliers": [],
           "discovered": [], "watchlist_changes": [], "errors": errors}
    lo, hi = wl["min_followers"], wl["max_followers"]
    seen = set(state.get("seen", []))

    # discovery: monthly, or whenever fewer than target creators are active
    active = [c for c in wl["creators"] if c.get("status") == "active"]
    last = state.get("last_discovery")
    # monthly only: filling the list weekly burned the free credits
    due = FORCE_DISCOVERY or not last or (today - dt.date.fromisoformat(last)).days >= 28
    if due:
        known = {(c["platform"], c["handle"].lower()) for c in wl["creators"]}
        tally = {}
        for kw in wl["discovery_keywords"]:
            try:
                res = api("/v1/tiktok/search/top", query=kw)
            except RuntimeError as e:
                errors.append(str(e))
                break
            items = first_list(res or {}, "items", "search_item_list", "aweme_list", "data", "videos")
            for it in items:
                a = it.get("aweme_info", it) if isinstance(it, dict) else None
                if not isinstance(a, dict):
                    continue
                p = tt_post(a)
                f = p["author_followers"]
                if not p["handle"] or not f or not (lo <= f <= hi):
                    continue
                vpf = (p["views"] or 0) / f
                key = ("tiktok", p["handle"].lower())
                t = tally.setdefault(key, {"handle": p["handle"], "followers": f, "hits": 0, "best_vpf": 0,
                                           "keywords": set(), "best_post": None})
                t["hits"] += 1
                t["keywords"].add(kw)
                if vpf > t["best_vpf"]:
                    t["best_vpf"], t["best_post"] = round(vpf, 2), p
        ranked = sorted(tally.values(), key=lambda t: (t["best_vpf"] * (1 + 0.5 * (t["hits"] - 1))), reverse=True)
        min_hits = wl.get("min_keyword_hits", 2)
        ranked = [t for t in ranked if t["hits"] >= min_hits]
        for t in ranked[:15]:
            key = ("tiktok", t["handle"].lower())
            entry = {"handle": t["handle"], "followers": t["followers"], "hits": t["hits"],
                     "best_views_per_follower": t["best_vpf"], "keywords": sorted(t["keywords"]),
                     "best_post": t["best_post"]}
            run["discovered"].append(entry)
            if key not in known:
                wl["creators"].append({"platform": "tiktok", "handle": t["handle"], "status": "candidate",
                                       "followers": t["followers"], "added": today.isoformat(),
                                       "why": f"search: {', '.join(sorted(t['keywords']))}"})
                known.add(key)
        state["last_discovery"] = today.isoformat()
        # auto-fill: promote best candidates until target size is reached
        active = [c for c in wl["creators"] if c.get("status") == "active"]
        need = wl["target_size"] - len(active)
        if need > 0 and wl.get("auto_promote", True):
            cands = [c for c in wl["creators"] if c.get("status") == "candidate"]
            for c in cands[:need]:
                c["status"] = "active"
                run["watchlist_changes"].append(f"promoted {c['platform']}:{c['handle']} ({c.get('followers')} followers)")

    for c in wl["creators"]:
        if c.get("status") != "active":
            continue
        try:
            followers, posts = (tt_creator if c["platform"] == "tiktok" else ig_creator)(c["handle"])
        except RuntimeError as e:
            errors.append(str(e))
            break
        if followers is None and not posts:
            c["misses"] = c.get("misses", 0) + 1
            if c["misses"] >= 2:
                c["status"] = "dropped"
                c["note"] = "not found twice"
                run["watchlist_changes"].append(f"dropped {c['platform']}:{c['handle']} (not found twice)")
            continue
        c["misses"] = 0
        c["followers"] = followers
        scored = score_creator(c, followers, posts, today)
        latest = max((p["posted"] for p in scored), default=None)
        run["creators"].append({"platform": c["platform"], "handle": c["handle"], "followers": followers,
                                "posts_scraped": len(scored), "latest_post": latest,
                                "median": scored[0]["creator_median"] if scored else None})
        if followers and followers > hi * 1.5:
            c["status"] = "graduated"
            run["watchlist_changes"].append(f"graduated {c['platform']}:{c['handle']} ({followers} followers)")
        elif latest and (today - dt.date.fromisoformat(latest)).days > 60:
            c["status"] = "inactive"
            run["watchlist_changes"].append(f"inactive {c['platform']}:{c['handle']} (last post {latest})")
        for p in scored:
            if is_outlier(p):
                p["new"] = p["id"] not in seen
                seen.add(p["id"])
                run["outliers"].append(p)

    run["outliers"].sort(key=lambda p: (p["x_median"] or 0) + (p["views_per_follower"] or 0), reverse=True)
    run["credits_used"] = calls
    os.makedirs(RUNS, exist_ok=True)
    with open(os.path.join(RUNS, f"{run['week']}.json"), "w") as f:
        json.dump(run, f, indent=1, ensure_ascii=False, default=list)
    state["seen"] = sorted(seen)[-3000:]
    json.dump(state, open(STATE, "w"), indent=1)
    json.dump(wl, open(WATCHLIST, "w"), indent=1, ensure_ascii=False)
    print(f"{run['week']}: {len(run['creators'])} creators, {len(run['outliers'])} outliers, "
          f"{len(run['discovered'])} discovered, {calls} credits, {len(errors)} errors")
    for e in errors[:20]:
        print("ERR", e)


if __name__ == "__main__":
    main()
