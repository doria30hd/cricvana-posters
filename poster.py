"""Cricvana auto poster: reads fresh topics from the Cloudflare scout, takes the real photo
from the news article itself (og:image), builds a premium poster with ImageMagick in a
different style each time, sends it to the Cricvana Poster bot with the caption attached (one tap copies it). Also makes on-demand posters for the /poster command (REQ env)."""
import json, os, re, subprocess, random, html, requests, datetime

SCOUT = "https://cricvana-scout.cricvana.workers.dev/topics"
TG = f"https://api.telegram.org/bot{os.environ['TG_TOKEN']}"
CHAT = os.environ["CHAT_ID"]
F = {k: os.path.abspath(v if os.path.exists(v) else f"fonts/{v}") for k, v in
     {"anton": "Anton-Regular.ttf", "bebas": "BebasNeue-Regular.ttf", "oswald": "Oswald.ttf"}.items()}
UA = {"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124 Safari/537.36"}

PALETTES = [  # (dark, accent, text)
    ("#07111f", "#ff9933", "#ffffff"), ("#120022", "#ff2e88", "#ffffff"),
    ("#001a12", "#22e07a", "#f2fff6"), ("#1a0b00", "#ffc400", "#fff8e6"),
    ("#00121f", "#00d1ff", "#ffffff"), ("#1c0000", "#ff3b30", "#ffffff"),
    ("#0d0d0d", "#e9d8a6", "#ffffff"), ("#0a0a2a", "#8a7dff", "#ffffff"),
]
STYLES = ["fade", "split", "magazine", "duotone", "bignumber"]


def sh(*a):
    subprocess.run(["convert", *a], check=True)


def load_state():
    try:
        return json.load(open("state.json"))
    except Exception:
        return {"done": [], "last_style": "", "last_pal": -1}


def og_image(url):
    try:
        h = requests.get(url, headers=UA, timeout=20).text
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', h) or \
            re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', h)
        return html.unescape(m.group(1)) if m else None
    except Exception:
        return None


def get_photo(url, path):
    img = og_image(url)
    if not img:
        return False
    try:
        r = requests.get(img, headers=UA, timeout=30)
        if r.status_code != 200 or len(r.content) < 20000:
            return False
        open(path, "wb").write(r.content)
        w, h = subprocess.check_output(["identify", "-format", "%w %h", path + "[0]"]).decode().split()
        return int(w) >= 600
    except Exception:
        return False


def txt(size, font, color, text, out, width=None, gravity="West"):
    a = ["-background", "none", "-fill", color, "-font", font, "-gravity", gravity]
    if width:
        a += ["-size", f"{width}x", f"caption:{text}"]
    else:
        a += ["-pointsize", str(size), f"label:{text}"]
    if width:
        a = ["-background", "none", "-fill", color, "-font", font, "-gravity", gravity,
             "-pointsize", str(size), "-size", f"{width}x", f"caption:{text}"]
    sh(*a, out)


def build(t, photo, style, pal, out):
    dark, acc, fg = pal
    W, H = 1080, 1350
    head = (t.get("headline") or "").upper()[:40]
    stat = re.sub(r"[^0-9/.\-]", "", str(t.get("stat") or ""))[:6]
    sub = (t.get("title") or "")[:110]
    base = "/tmp/base.png"
    if style == "split":
        sh(photo + "[0]", "-resize", f"{W}x{int(H*0.62)}^", "-gravity", "center", "-extent", f"{W}x{int(H*0.62)}",
           "-modulate", "105,115", "-unsharp", "0x1", "/tmp/p.png")
        sh("-size", f"{W}x{H}", f"xc:{dark}", "/tmp/p.png", "-gravity", "north", "-composite",
           "(", "-size", f"{W}x14", f"xc:{acc}", ")", "-gravity", "north", "-geometry", f"+0+{int(H*0.62)}", "-composite", base)
    elif style == "duotone":
        sh(photo + "[0]", "-resize", f"{W}x{H}^", "-gravity", "center", "-extent", f"{W}x{H}",
           "-colorspace", "gray", "-sigmoidal-contrast", "4,50%", "+level-colors", f"{dark},{acc}", "/tmp/p.png")
        sh("/tmp/p.png", "(", "-size", f"{W}x{H}", "gradient:none-" + dark, ")", "-composite", base)
    elif style == "magazine":
        sh(photo + "[0]", "-resize", f"{W}x{H}^", "-gravity", "center", "-extent", f"{W}x{H}", "-modulate", "100,110",
           "(", "-size", f"{W}x{H}", "gradient:none-#000000cc", ")", "-composite",
           "-stroke", acc, "-strokewidth", "10", "-fill", "none", "-draw", f"rectangle 30,30 {W-30},{H-30}", base)
    else:  # fade / bignumber
        sh(photo + "[0]", "-resize", f"{W}x{H}^", "-gravity", "north", "-extent", f"{W}x{H}", "-modulate", "100,112",
           "(", "-size", f"{W}x{int(H*0.55)}", f"gradient:none-{dark}", ")", "-gravity", "south", "-geometry", f"+0+{int(H*0.12)}", "-composite",
           "(", "-size", f"{W}x{int(H*0.13)}", f"xc:{dark}", ")", "-gravity", "south", "-composite", base)
    # brand top-left
    txt(54, F["bebas"], fg, "CRICVANA", "/tmp/brand.png")
    sh(base, "(", "-size", "10x52", f"xc:{acc}", ")", "-gravity", "northwest", "-geometry", "+54+56", "-composite",
       "/tmp/brand.png", "-geometry", "+76+52", "-composite", base)
    # headline + sub
    hs = 120 if len(head) <= 14 else 96 if len(head) <= 24 else 78
    txt(hs, F["anton"], fg, head, "/tmp/head.png", width=W - 120 if style != "bignumber" else 640)
    txt(30, F["oswald"], "#d6dde6", sub, "/tmp/sub.png", width=W - 120)
    hh = int(subprocess.check_output(["identify", "-format", "%h", "/tmp/head.png"]))
    y_sub = 70
    y_head = y_sub + 60
    sh(base, "/tmp/sub.png", "-gravity", "southwest", "-geometry", f"+60+{y_sub}", "-composite",
       "(", "-size", "220x8", f"xc:{acc}", ")", "-geometry", f"+60+{y_sub+52}", "-composite",
       "/tmp/head.png", "-geometry", f"+60+{y_head+16}", "-composite", base)
    if stat:
        ss = 260 if style == "bignumber" else 170
        txt(ss, F["anton"], acc, stat, "/tmp/stat.png")
        sh(base, "/tmp/stat.png", "-gravity", "southeast", "-geometry", f"+60+{y_head+hh+10 if style!='bignumber' else y_head}", "-composite", base)
    add_logo(base, style)
    sh(base, "-quality", "92", out)


def add_logo(base, style):
    """Place the Cricvana logo where it fits best: the calmer/darker free corner, sized to the style."""
    logo = os.path.abspath("logo.png")
    if not os.path.exists(logo):
        return
    size = {"magazine": 150, "bignumber": 120, "split": 130}.get(style, 125)
    sh(logo, "-resize", f"{size}x{size}", "(", "+clone", "-background", "black", "-shadow", "60x6+0+4", ")",
       "+swap", "-background", "none", "-layers", "merge", "+repage", "/tmp/logo_s.png")
    # candidate spots: top-right, or right-middle above the stat (never over headline/brand)
    spots = {"top-right": ("northeast", 50, 45)}
    if style == "split":
        spots["mid-right"] = ("northeast", 50, 1350 * 0.62 + 30)
    best, bv = None, 9e9
    for k, (g, x, y) in spots.items():
        crop = f"{size}x{size}+{1080 - x - size}+{int(y)}"
        v = float(subprocess.check_output(["convert", base, "-crop", crop, "-colorspace", "gray",
                  "-format", "%[fx:standard_deviation*3+mean]", "info:"]).decode())
        if v < bv:
            best, bv = (g, x, int(y)), v
    g, x, y = best
    sh(base, "/tmp/logo_s.png", "-gravity", g, "-geometry", f"+{x}+{y}", "-composite", base)


def tg_send(photo, caption, silent=True):
    """One message: photo + caption attached. Whole caption is one <code> block, so one tap copies it."""
    cap = caption.strip()
    while len(html.escape(cap)) > 1000:
        cap = cap[:-20]
    r = requests.post(f"{TG}/sendPhoto", data={"chat_id": CHAT, "disable_notification": silent, "parse_mode": "HTML",
                      "caption": "<code>" + html.escape(cap) + "</code>"}, files={"photo": open(photo, "rb")}, timeout=60).json()
    if not r.get("ok"):
        print("tg fail", r)
    return r.get("ok")


def tg_text(text):
    requests.post(f"{TG}/sendMessage", data={"chat_id": CHAT, "text": text}, timeout=30)


def daily_styles():
    """Fresh palettes/layouts researched daily by the Cloudflare scout (self-upgrade)."""
    global PALETTES, STYLES
    try:
        o = requests.get(SCOUT.replace("/topics", "/styles"), timeout=60).json()
        new = [(p["dark"], p["accent"], p["text"]) for p in o.get("palettes", [])]
        if new:
            PALETTES = new + PALETTES[:3]
        lay = [l for l in o.get("layouts", []) if l in STYLES]
        if len(lay) >= 2:
            STYLES = lay
    except Exception:
        pass


def make_one(t, st, out, silent):
    links = [l for l in ([t.get("link")] + (t.get("links") or [])) if l]
    link = next((l for l in links if get_photo(l, "/tmp/photo.jpg")), None)
    if not link:
        return False
    style = random.choice([s for s in STYLES if s != st["last_style"]])
    pi = random.choice([i for i in range(len(PALETTES)) if i != st["last_pal"]])
    try:
        build(t, "/tmp/photo.jpg", style, PALETTES[pi], out)
    except Exception as e:
        print("build failed", e)
        return False
    src = re.sub(r"^www\.|^sports\.", "", (re.findall(r"https?://([^/]+)", link) or [""])[0])
    cap = (t.get("caption") or "").strip() + (f"\n\nPhoto: {src}" if src else "")
    if tg_send(out, cap, silent):
        st["last_style"], st["last_pal"] = style, pi
        return True
    return False


def main():
    st = load_state()
    daily_styles()
    req = os.environ.get("REQ", "").strip()
    if req:  # on-demand poster from the /poster command: notify, not silent
        try:
            t = json.loads(req)
        except Exception:
            t = None
        ok = bool(t) and make_one(t, st, "/tmp/poster_req.jpg", silent=False)
        if not ok:
            tg_text("😕 Is topic ki achhi asli photo nahi mili, poster nahi ban paya. Thoda alag topic try karo ya /poster bina topic ke bhejo.")
        json.dump(st, open("state.json", "w"))
        print("request", ok)
        return
    try:
        topics = requests.get(SCOUT, timeout=20).json()
    except Exception:
        topics = []
    made = 0
    for t in topics:
        key = (t.get("link") or t.get("title") or "")[:200]
        if key in st["done"] or made >= 2 or (t.get("score") or 0) < 8:
            continue
        st["done"] = (st["done"] + [key])[-300:]
        if make_one(t, st, f"/tmp/poster_{made}.jpg", silent=True):
            made += 1
    json.dump(st, open("state.json", "w"))
    print("made", made)


if __name__ == "__main__":
    main()
