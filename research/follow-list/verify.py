"""One-off: discover and verify accounts for Red Acorn to follow (ScrapeCreators).
Reads request.json, writes out/<name>.json. Budget-capped."""
import datetime as dt, json, os, sys, time, urllib.parse, urllib.request, urllib.error

API = "https://api.scrapecreators.com"
KEY = os.environ.get("SCRAPECREATORS_API_KEY", "")
calls, errors = 0, []

def api(path, budget, **params):
    global calls
    if calls >= budget:
        errors.append(f"budget reached, skipped {path} {params}"); return None
    calls += 1
    url = f"{API}{path}?{urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})}"
    req = urllib.request.Request(url, headers={"x-api-key": KEY, "accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read()[:300].decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(5 * (attempt + 1)); continue
            errors.append(f"{path} {params}: HTTP {e.code} {body}"); return None
        except Exception as e:
            if attempt < 2: time.sleep(5); continue
            errors.append(f"{path} {params}: {e}"); return None

def find(obj, *keys, depth=0):
    if depth > 5 or not isinstance(obj, (dict, list)): return None
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and obj[k] not in (None, ""): return obj[k]
        children = list(obj.values())
    else:
        children = obj[:3]
    for v in children:
        if isinstance(v, (dict, list)):
            got = find(v, *keys, depth=depth + 1)
            if got not in (None, ""): return got
    return None

def all_dicts_with(obj, key, depth=0, out=None):
    out = [] if out is None else out
    if depth > 7: return out
    if isinstance(obj, dict):
        if key in obj: out.append(obj)
        for v in obj.values(): all_dicts_with(v, key, depth + 1, out)
    elif isinstance(obj, list):
        for v in obj: all_dicts_with(v, key, depth + 1, out)
    return out

def num(x):
    try: return int(x)
    except (TypeError, ValueError): return None

def day(ts):
    ts = num(ts)
    return dt.datetime.utcfromtimestamp(ts).date().isoformat() if ts else None

def ig_profile(h, budget):
    p = api("/v1/instagram/profile", budget, handle=h)
    if not p: return {"handle": h, "exists": False}
    u = find(p, "user") or p
    f = find(u, "edge_followed_by", "follower_count")
    times = [day(n.get("taken_at_timestamp") or n.get("taken_at")) for n in all_dicts_with(u, "taken_at_timestamp")] or \
            [day(n.get("taken_at")) for n in all_dicts_with(u, "taken_at")]
    times = sorted([t for t in times if t], reverse=True)
    mc = find(u, "edge_owner_to_timeline_media", "media_count")
    return {"handle": h, "exists": bool(find(u, "username")), "name": find(u, "full_name"),
            "followers": num(f.get("count")) if isinstance(f, dict) else num(f),
            "posts": num(mc.get("count")) if isinstance(mc, dict) else num(mc),
            "private": find(u, "is_private"), "bio": (find(u, "biography") or "")[:200],
            "recent_posts": times[:5]}

def tt_profile(h, budget):
    p = api("/v1/tiktok/profile", budget, handle=h)
    out = {"handle": h, "exists": bool(p and find(p, "uniqueId", "unique_id"))}
    if p:
        out.update(name=find(p, "nickname"), followers=num(find(p, "followerCount", "follower_count")),
                   videos=num(find(p, "videoCount", "aweme_count")), bio=(find(p, "signature") or "")[:200])
    v = api("/v3/tiktok/profile/videos", budget, handle=h)
    times = sorted([d for d in (day(a.get("create_time") or a.get("createTime")) for a in all_dicts_with(v or {}, "aweme_id")) if d], reverse=True)
    out["recent_posts"] = times[:5]
    return out

def tt_search(q, budget):
    r = api("/v1/tiktok/search/keyword", budget, query=q, date_posted="this-month")
    rows = []
    for a in all_dicts_with(r or {}, "aweme_id"):
        au = a.get("author") or {}
        st = a.get("statistics") or {}
        rows.append({"handle": au.get("unique_id"), "name": au.get("nickname"),
                     "followers": num(au.get("follower_count")), "posted": day(a.get("create_time")),
                     "views": num(st.get("play_count")), "desc": (a.get("desc") or "")[:140], "q": q})
    return rows

def tt_users(q, budget):
    r = api("/v1/tiktok/search/users", budget, query=q)
    rows = []
    for u in all_dicts_with(r or {}, "user_info"):
        ui = u["user_info"]
        rows.append({"handle": ui.get("unique_id"), "name": ui.get("nickname"),
                     "followers": num(ui.get("follower_count")), "bio": (ui.get("signature") or "")[:140], "q": q})
    return rows

def ig_search(q, budget):
    r = api("/v1/instagram/search/profiles", budget, query=q)
    rows = []
    for u in all_dicts_with(r or {}, "username"):
        rows.append({"handle": u.get("username"), "name": u.get("full_name"),
                     "followers": num(u.get("follower_count") or find(u, "count")), "q": q})
    return rows

def ig_reels(q, budget):
    r = api("/v2/instagram/reels/search", budget, query=q)
    rows = []
    for it in all_dicts_with(r or {}, "taken_at") + all_dicts_with(r or {}, "taken_at_timestamp"):
        o = it.get("owner") or it.get("user") or {}
        rows.append({"handle": o.get("username"), "name": o.get("full_name"),
                     "followers": num(o.get("follower_count")), "posted": day(it.get("taken_at") or it.get("taken_at_timestamp")),
                     "views": num(it.get("play_count") or it.get("video_play_count")), "q": q})
    return rows

def main():
    req = json.load(open(sys.argv[1]))
    out = {"run": req["name"], "at": dt.datetime.utcnow().isoformat(timespec="seconds")}
    if not KEY:
        out["error"] = "SCRAPECREATORS_API_KEY is not set"
    else:
        b = req.get("budget", 60)
        out["ig_profiles"] = [ig_profile(h, b) for h in req.get("ig_profiles", [])]
        out["tt_profiles"] = [tt_profile(h, b) for h in req.get("tt_profiles", [])]
        out["tt_search"] = [r for q in req.get("tt_search", []) for r in tt_search(q, b)]
        out["tt_users"] = [r for q in req.get("tt_users", []) for r in tt_users(q, b)]
        out["ig_search"] = [r for q in req.get("ig_search", []) for r in ig_search(q, b)]
        out["ig_reels"] = [r for q in req.get("ig_reels", []) for r in ig_reels(q, b)]
    out["calls"], out["errors"] = calls, errors
    os.makedirs("research/follow-list/out", exist_ok=True)
    json.dump(out, open(f"research/follow-list/out/{req['name']}.json", "w"), indent=1, ensure_ascii=False)

if __name__ == "__main__":
    main()
