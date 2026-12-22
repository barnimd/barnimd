"""Draws the animated SVGs used in the profile README.

    python scripts/arcade.py pacman     contribution calendar as a Pac-Man level (run daily by CI)
    python scripts/arcade.py art        header, invaders, game covers and buttons (run by hand)

Standard library only. The five colours are the block colours from my game Blocky:
yellow plays Pac-Man, the other four play the ghosts.
"""
import json
import os
import random
import re
import sys
import urllib.request
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
GLYPHS = json.loads((ROOT / "scripts" / "glyphs.json").read_text("ascii"))  # Fredoka SemiBold outlines (OFL)

RED, BLUE, GREEN, YELLOW, PURPLE = "#ff4059", "#26bfff", "#8ce633", "#ffcc26", "#b34dff"
BLOCKS = [RED, BLUE, GREEN, YELLOW, PURPLE]
NAVY, SLOT, LINE = "#12152b", "#191d3a", "#2b3163"
CREAM, MUTED, PELLET = "#fff8ef", "#a9b0dc", "#ffd9c2"


# ---------- SVG helpers ----------

def n(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") if v else "0"


def shade(hex_colour, k):
    """k < 0 darkens, k > 0 lightens."""
    rgb = [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]
    rgb = [round(c * (1 + k)) if k < 0 else round(c + (255 - c) * k) for c in rgb]
    return "#%02x%02x%02x" % tuple(rgb)


def text_width(s, size):
    return sum(GLYPHS[c][0] for c in s) * size / 1000


def text(s, x, y, size, fill, anchor="start", attrs=""):
    x -= {"start": 0, "middle": .5, "end": 1}[anchor] * text_width(s, size)
    out, pen = [], 0
    for c in s:
        adv, d = GLYPHS[c]
        if d:
            out.append(f'<path transform="translate({pen})" d="{d}"/>')
        pen += adv
    return f'<g transform="translate({n(x)} {n(y)}) scale({size / 1000:g})" fill="{fill}" {attrs}>{"".join(out)}</g>'


def keyframes(name, points, total):
    """points: [(seconds, css)]. Points that share a moment are nudged apart so the jump is instant."""
    out, last = [], -1.0
    for t, css in points:
        p = max(100 * t / total, last + .001 if last >= 0 else 0)
        p = min(p, 100)
        out.append(f"{p:.3f}".rstrip("0").rstrip(".") + "%{" + css + "}")
        last = p
    return f"@keyframes {name}{{{''.join(out)}}}"


def svg(w, h, title, css, body):
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img">'
        f"<title>{title}</title><style>{css}"
        "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
        f"</style>{body}</svg>\n"
    )


def save(name, content):
    ASSETS.mkdir(exist_ok=True)
    (ASSETS / name).write_text(content, "utf-8", newline="\n")
    print(f"assets/{name}  {len(content) / 1024:.0f} KB")


def block(colour, s):
    """One Blocky block, top left at 0,0."""
    e = s * .1
    return (
        f'<rect width="{n(s)}" height="{n(s)}" rx="{n(s * .16)}" fill="{shade(colour, -.32)}"/>'
        f'<rect x="{n(e)}" y="{n(e * .8)}" width="{n(s - 2 * e)}" height="{n(s - 2.2 * e)}" rx="{n(s * .1)}" fill="{colour}"/>'
        f'<rect x="{n(e * 1.7)}" y="{n(e * 1.5)}" width="{n(s - 3.4 * e)}" height="{n(e * .9)}" rx="{n(e * .45)}" fill="#fff" opacity=".35"/>'
    )


# ---------- Pac-Man on the contribution calendar ----------

DIRS = [(1, 0), (0, 1), (-1, 0), (0, -1)]
ROWS = 7


def fetch_calendar(user):
    req = urllib.request.Request(f"https://github.com/users/{user}/contributions", headers={"User-Agent": "profile-arcade"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return parse_calendar(r.read().decode("utf-8"))


def parse_calendar(html):
    days = {}
    for tag in re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", html):
        date = re.search(r'data-date="([\d-]+)"', tag)
        level = re.search(r'data-level="(\d)"', tag)
        cell = re.search(r'id="contribution-day-component-(\d+)-(\d+)"', tag)
        if date and level and cell:
            days[int(cell[2]), int(cell[1])] = (date[1], int(level[1]))
    total = re.search(r"([\d,]+)\s+contributions?\s+in the last year", html)
    if len(days) < 300 or not total:
        raise SystemExit("GitHub changed the calendar markup; keeping the previous image.")
    return days, total[1]


def month_starts(days):
    """Columns where a new month begins, as {column: 'Jan'}."""
    names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    out, prev = {}, None
    for c in range(max(c for c, _ in days) + 1):
        first = days.get((c, 0)) or days[min(k for k in days if k[0] == c)]
        m = int(first[0][5:7])
        if m != prev:
            out[c] = names[m - 1]
        prev = m
    return out


class Level:
    """Every month is a room; the walls between months have doors."""

    def __init__(self, days):
        self.cols = max(c for c, _ in days) + 1
        self.months = month_starts(days)
        self.walls = set()
        for c in self.months:
            if c:
                rng = random.Random(self.months[c])
                doors = rng.sample(range(ROWS), 3)
                self.walls |= {(c, r) for r in range(ROWS) if r not in doors}

    def steps(self, cell):
        c, r = cell
        for dc, dr in DIRS:
            a, b = c + dc, r + dr
            if 0 <= a < self.cols and 0 <= b < ROWS and not (dc and (max(c, a), r) in self.walls):
                yield a, b

    def flood(self, start, blocked=()):
        dist, prev, q = {start: 0}, {}, deque([start])
        while q:
            cur = q.popleft()
            for nxt in self.steps(cur):
                if nxt not in dist and nxt not in blocked:
                    dist[nxt], prev[nxt] = dist[cur] + 1, cur
                    q.append(nxt)
        return dist, prev


def play(level, pellets, seed):
    """Simulates one round. Pac-Man never loses: ghosts always stay two cells short of him."""
    rng = random.Random(seed)
    home = (level.cols - 1, 3)
    pac = (0, 3)
    left = dict(pellets)
    ghosts = [{"at": (min(level.cols - 1, int(level.cols * f)), r), "from": None, "mode": "chase"}
              for f, r in ((.45, 1), (.6, 5), (.75, 2), (.9, 4))]
    log = {"pac": [pac], "ghosts": [[(g["at"], "chase")] for g in ghosts], "eaten": {}}
    if pac in left:
        log["eaten"][pac] = 0
        del left[pac]
    fright, hungry = 0, 0
    for step in range(1, 900):
        if not left:
            break
        danger = set()
        for g in ghosts:
            if g["mode"] == "chase":
                danger |= {g["at"], *level.steps(g["at"])}
        dist, prev = level.flood(pac, danger - {pac})
        goals = [c for c in left if c in dist]
        if fright > 4:
            goals += [g["at"] for g in ghosts if g["mode"] == "fright" and dist.get(g["at"], 99) <= 7]
        if goals:
            goal = min(goals, key=lambda c: (dist[c], c))
            while goal != pac and prev[goal] != pac:
                goal = prev[goal]
            pac = goal
        else:
            safe = [c for c in level.steps(pac) if c not in danger]
            if safe:
                pac = rng.choice(safe)
        log["pac"].append(pac)
        hungry += 1
        if pac in left:
            hungry = 0
            log["eaten"][pac] = step
            if left.pop(pac) == 4:
                fright = 34
                for g in ghosts:
                    if g["mode"] == "chase":
                        g["mode"], g["from"] = "fright", None
        fright = max(0, fright - 1)
        from_pac, _ = level.flood(pac)
        for i, g in enumerate(ghosts):
            if g["mode"] == "fright" and not fright:
                g["mode"] = "chase"
            if g["mode"] == "fright" and from_pac.get(g["at"], 99) <= 1:
                g["mode"] = "eyes"
            opts = list(level.steps(g["at"]))
            if g["mode"] == "eyes":
                to_home, _ = level.flood(home)
                if g["at"] == home:
                    g["mode"] = "chase"
                else:
                    g["at"] = min(opts, key=lambda c: to_home[c])
            elif g["mode"] == "fright":
                if step % 2:
                    g["at"] = max(opts, key=lambda c: (from_pac[c], rng.random()))
            elif (step + i) % 4:
                opts = [c for c in opts if from_pac[c] > 2 and c != g["from"]] or [c for c in opts if from_pac[c] > 2]
                if from_pac[g["at"]] <= 1 and not opts:
                    opts = [max(level.steps(g["at"]), key=lambda c: from_pac[c])]
                roam = (step + 17 * i) % 60 < 14 or hungry > 25 or from_pac[g["at"]] < 5
                if opts:
                    new = rng.choice(opts) if roam or rng.random() < .15 * i else min(opts, key=lambda c: from_pac[c])
                    g["from"], g["at"] = g["at"], new
            log["ghosts"][i].append((g["at"], g["mode"]))
    log["left"] = len(left)
    return log


def turning_points(cells):
    """Indexes where the direction of travel changes, plus both ends."""
    keep = [0]
    for i in range(1, len(cells) - 1):
        a, b, c = cells[i - 1:i + 2]
        if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1]):
            keep.append(i)
    return keep + [len(cells) - 1]


def pacman(user):
    source = os.environ.get("CALENDAR_HTML")
    days, total = parse_calendar(Path(source).read_text("utf-8")) if source else fetch_calendar(user)
    level = Level(days)
    pellets = {cell: lv for cell, (_, lv) in days.items() if lv}
    runs = [play(level, pellets, seed) for seed in range(24)]
    log = min(runs, key=lambda r: (r["left"], len(r["pac"])))

    W, X0, Y0 = 880, 28, 84
    P = (W - 2 * X0) / level.cols
    H = round(Y0 + ROWS * P + 26)
    tick, steps = .115, len(log["pac"]) - 1
    done = steps * tick
    T = done + 2.4

    def pos(cell):
        return X0 + (cell[0] + .5) * P, Y0 + (cell[1] + .5) * P

    def move(cell):
        x, y = pos(cell)
        return f"transform:translate({n(x)}px,{n(y)}px)"

    css = [f".a{{animation-duration:{n(T)}s;animation-iteration-count:infinite;animation-timing-function:linear}}",
           ".s{animation-timing-function:step-end}"]
    body = [f'<rect width="{W}" height="{H}" rx="14" fill="{NAVY}"/>']

    # Heads-up display
    body.append(text(f"{total} contributions in the last year", X0, 38, 20, CREAM))
    x = W - X0 - text_width("more", 13)
    body.append(text("more", x, 37, 13, MUTED))
    for r in (5.2, 3.9, 2.9, 2):
        x -= 14
        body.append(f'<circle cx="{n(x)}" cy="33" r="{r}" fill="{PELLET}"/>')
    body.append(text("fewer", x - 12, 37, 13, MUTED, "end"))
    starts = sorted(level.months) + [level.cols]
    for c, following in zip(starts, starts[1:]):
        if following - c >= 3 or (c and following == level.cols and following - c > 1):
            body.append(text(level.months[c], X0 + c * P + 3, Y0 - 12, 12, MUTED))

    # Maze: outer double wall, then month walls
    maze = [f'<rect x="{n(X0 - g)}" y="{n(Y0 - g)}" width="{n(W - 2 * X0 + 2 * g)}" height="{n(ROWS * P + 2 * g)}" rx="{n(5 + g)}"/>'
            for g in (2, 6)]
    d = ""
    for c in sorted({c for c, _ in level.walls}):
        r = 0
        while r < ROWS:
            if (c, r) in level.walls:
                top = r
                while (c, r + 1) in level.walls:
                    r += 1
                d += f"M{n(X0 + c * P)} {n(Y0 + top * P + 3)}V{n(Y0 + (r + 1) * P - 3)}"
            r += 1
    maze.append(f'<path d="{d}" stroke-width="2.6"/>')
    css.append(keyframes("w", [(0, "stroke:#4657e8")] + [(done + .3 + .22 * i, f"stroke:{('#fff', '#4657e8')[i % 2]}") for i in range(8)]
                         + [(T, "stroke:#4657e8")], T))
    body.append(f'<g class="a s" style="animation-name:w" fill="none" stroke="#4657e8" stroke-width="1.6" stroke-linecap="round">{"".join(maze)}</g>')

    # Pellets: quiet days are specks, busier days are bigger, the busiest are power pellets
    specks = "".join(f"M{n(pos(c)[0])} {n(pos(c)[1])}h0" for c in days if c not in pellets)
    body.append(f'<path d="{specks}" stroke="#4a5190" stroke-width="1.8" stroke-linecap="round"/>')
    css.append("@keyframes b{50%{opacity:.25}}.p{animation:b .5s step-end infinite}")
    for i, (cell, lv) in enumerate(sorted(pellets.items())):
        x, y = pos(cell)
        dot = f'<circle cx="{n(x)}" cy="{n(y)}" r="{(0, 2, 2.9, 3.9, 5.2)[lv]}"{' class="p"' if lv == 4 else ""}/>'
        if cell in log["eaten"]:
            t = log["eaten"][cell] * tick
            css.append(keyframes(f"e{i}", [(0, "opacity:1"), (t, "opacity:0"), (T - .1, "opacity:1"), (T, "opacity:1")], T))
            dot = f'<g class="a s" style="animation-name:e{i}">{dot}</g>'
        body.append(f'<g fill="{PELLET}">{dot}</g>')

    # Ghosts
    r = P * .46
    hem = "".join(f"L{n(r - (2 * k + 1) * r / 3)} {n(r * .72)}L{n(r - (2 * k + 2) * r / 3)} {n(r)}" for k in range(3))
    shape = f"M{n(-r)} {n(r)}V0A{n(r)} {n(r)} 0 0 1 {n(r)} 0V{n(r)}{hem}Z"
    for i, colour in enumerate((RED, BLUE, GREEN, PURPLE)):
        track = log["ghosts"][i]
        cells = [c for c, _ in track]
        css.append(keyframes(f"g{i}", [(k * tick, move(cells[k])) for k in turning_points(cells)] + [(T, move(cells[-1]))], T))
        looks = {"chase": f"fill:{colour};opacity:1", "fright": "fill:#5f70ff;opacity:1", "eyes": f"fill:{colour};opacity:0"}
        modes = [m for _, m in track]
        changes = [(0, looks[modes[0]])] + [(k * tick, looks[modes[k]]) for k in range(1, len(modes)) if modes[k] != modes[k - 1]]
        css.append(keyframes(f"m{i}", changes + [(T, looks[modes[-1]])], T))
        gx, gy = pos(cells[0])
        eyes = "".join(f'<circle cx="{n(s * r * .4)}" cy="{n(-r * .12)}" r="{n(r * .32)}" fill="#fff"/>'
                       f'<circle cx="{n(s * r * .4 - r * .1)}" cy="{n(-r * .08)}" r="{n(r * .16)}" fill="{NAVY}"/>' for s in (-1, 1))
        body.append(f'<g class="a" style="animation-name:g{i}" transform="translate({n(gx)} {n(gy)})">'
                    f'<path class="a s" style="animation-name:m{i}" fill="{colour}" d="{shape}"/>{eyes}</g>')

    # Pac-Man
    cells = log["pac"]
    css.append(keyframes("pm", [(k * tick, move(cells[k])) for k in turning_points(cells)] + [(T, move(cells[-1]))], T))
    face = {(1, 0): "rotate(0deg)", (-1, 0): "scaleX(-1)", (0, 1): "rotate(90deg)", (0, -1): "rotate(-90deg)"}
    turns, cur = [(0, "transform:rotate(0deg)")], (1, 0)
    for k in range(1, len(cells)):
        d = (cells[k][0] - cells[k - 1][0], cells[k][1] - cells[k - 1][1])
        if d in face and d != cur:
            turns.append(((k - 1) * tick, f"transform:{face[d]}"))
            cur = d
    css.append(keyframes("pt", turns + [(T, turns[-1][1])], T))
    css.append("@keyframes u{0%,100%{transform:rotate(-38deg)}50%{transform:rotate(-4deg)}}"
               "@keyframes l{0%,100%{transform:rotate(38deg)}50%{transform:rotate(4deg)}}"
               ".u{animation:u .23s linear infinite}.l{animation:l .23s linear infinite}")
    r = P * .5
    px, py = pos(cells[0])
    body.append(f'<g class="a" style="animation-name:pm" transform="translate({n(px)} {n(py)})">'
                f'<g class="a s" style="animation-name:pt" fill="{YELLOW}">'
                f'<path class="u" transform="rotate(-38)" d="M{n(-r)} 0A{n(r)} {n(r)} 0 0 1 {n(r)} 0Z"/>'
                f'<path class="l" transform="rotate(38)" d="M{n(-r)} 0A{n(r)} {n(r)} 0 0 0 {n(r)} 0Z"/></g></g>')

    save("pacman.svg", svg(W, H, f"Pac-Man eats my GitHub calendar: {total} contributions in the last year", "".join(css), "".join(body)))
    print(f"{len(pellets)} pellets, {log['left']} left, loop {T:.0f}s")


# ---------- Header: my name, built from Blocky blocks ----------

LETTERS = {
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
}


def header():
    P, S, W, H = 32, 29, 880, 344
    X0, Y0 = 8, 12
    rng = random.Random(11)
    cells = [(2 + 6 * i + x, 1 + y) for i, ch in enumerate("BARA") for y, row in enumerate(LETTERS[ch]) for x, v in enumerate(row) if v == "#"]
    colour = {}
    for c in cells:
        near = {colour.get((c[0] + dx, c[1] + dy)) for dx, dy in ((-1, 0), (0, -1), (-1, -1), (1, -1))}
        colour[c] = rng.choice([k for k in range(5) if k not in near])

    css = ["@keyframes d{0%{transform:translateY(-330px)}62%{transform:translateY(0)}78%{transform:translateY(-7px)}100%{transform:translateY(0)}}"
           ".d{animation:d .75s cubic-bezier(.5,0,.8,.6) backwards}"]
    loop, swaps, used = 16, {}, set()
    pairs = [(a, b) for a in cells for b in ((a[0] + 1, a[1]), (a[0], a[1] + 1)) if b in colour]
    rng.shuffle(pairs)
    for a, b in pairs:
        if len(swaps) >= 24 or a in used or b in used:
            continue
        i = len(swaps) // 2
        used |= {a, b}
        t0, t1 = .6 + i * .62, 8.4 + i * .6
        for p, q in ((a, b), (b, a)):
            away = f"transform:translate({(q[0] - p[0]) * P}px,{(q[1] - p[1]) * P}px)"
            rest = "transform:translate(0,0)"
            name = f"s{len(swaps)}"
            swaps[p] = name
            css.append(keyframes(name, [(0, rest), (t0, rest), (t0 + .3, away), (t1, away), (t1 + .3, rest), (loop, rest)], loop))
    css.append(f".s{{animation-duration:{loop}s;animation-delay:2.6s;animation-iteration-count:infinite;animation-timing-function:ease-in-out}}")

    slots = "".join(f'<rect x="{X0 + c * P + 1.5}" y="{Y0 + r * P + 1.5}" width="{S}" height="{S}" rx="5"/>'
                    for r in range(10) for c in range(27) if (c, r) not in colour and r < 8)
    defs = "".join(f'<g id="b{i}">{block(c, S)}</g>' for i, c in enumerate(BLOCKS))
    body = [f'<defs>{defs}<clipPath id="c"><rect width="{W}" height="{H}" rx="14"/></clipPath></defs>'
            f'<g clip-path="url(#c)"><rect width="{W}" height="{H}" fill="{NAVY}"/><g fill="{SLOT}">{slots}</g>']
    for c, r in sorted(cells, key=lambda k: (-k[1], k[0])):
        use = f'<use href="#b{colour[c, r]}"/>'
        if (c, r) in swaps:
            use = f'<g class="s" style="animation-name:{swaps[c, r]}">{use}</g>'
        delay = (c - 2) * .045 + (7 - r) * .09
        body.append(f'<g transform="translate({X0 + c * P + 1.5} {Y0 + r * P + 1.5})"><g class="d" style="animation-delay:{n(delay)}s">{use}</g></g>')
    left, right = X0 + 2 * P + 1.5, X0 + 25 * P - 1.5
    body.append(text("Bara Nur Imaduddin", left, 312, 28, CREAM))
    body.append(text("Game developer, Unity and C#", right, 312, 22, MUTED, "end"))
    body.append("</g>")
    save("header.svg", svg(W, H, "Bara Nur Imaduddin, game developer, Unity and C#", "".join(css), "".join(body)))


# ---------- Space Invaders ----------

SPRITES = {
    "squid": (["...##...", "..####..", ".######.", "##.##.##", "########", "..#..#..", ".#.##.#.", "#.#..#.#"],
              ["...##...", "..####..", ".######.", "##.##.##", "########", ".#.##.#.", "#......#", ".#....#."]),
    "crab": (["..#.....#..", "...#...#...", "..#######..", ".##.###.##.", "###########", "#.#######.#", "#.#.....#.#", "...##.##..."],
             ["..#.....#..", "#..#...#..#", "#.#######.#", "###.###.###", "###########", ".#########.", "..#.....#..", ".#.......#."]),
    "octo": (["....####....", ".##########.", "############", "###..##..###", "############", "...##..##...", "..##.##.##..", "##........##"],
             ["....####....", ".##########.", "############", "###..##..###", "############", "..###..###..", ".##..##..##.", "..##....##.."]),
}


def pixels(rows, s):
    w = len(rows[0])
    d = ""
    for y, row in enumerate(rows):
        for m in re.finditer("#+", row):
            d += f"M{n((m.start() - w / 2) * s)} {n((y - 4) * s)}h{n(len(m[0]) * s)}v{n(s)}h{n(-len(m[0]) * s)}z"
    return d


def invaders():
    W, H, S = 880, 236, 2.2
    COLS, GX, GY, TOP = 11, 46, 28, 32
    kinds = [("squid", PURPLE), ("crab", BLUE), ("crab", GREEN), ("octo", YELLOW), ("octo", RED)]
    beat, hop, hops = .45, 11, 24
    left = 60

    def march(t):
        k = int(t / beat) % (2 * hops)
        return left + hop * (k if k <= hops else 2 * hops - k)

    rng = random.Random(4)
    alive = {(c, r) for c in range(COLS) for r in range(5)}
    ship_y, speed, t, x = 208, 620, .8, 440.0
    ship, shots, dead = [(0, x), (.8, x)], [], {}
    while alive:
        bottom = {c: max(r for a, r in alive if a == c) for c, _ in alive}
        choices = sorted(bottom, key=lambda c: abs(march(t) + c * GX - x) + rng.random() * 130)
        c = choices[0]
        r = bottom[c]
        y = TOP + r * GY
        fire = t + .12
        for _ in range(80):
            hit = fire + (ship_y - 14 - y) / speed
            tx = march(hit) + c * GX
            if fire >= t + max(.2, abs(tx - x) / 520):
                break
            fire += .02
        ship += [(fire, tx)]
        shots.append((fire, hit, tx, y))
        dead[c, r] = hit
        alive.discard((c, r))
        t, x = fire, tx
    end = max(dead.values())
    laps = 2 * hops * beat
    T = laps * (int((end + 1.5) / laps) + 1)
    ship += [(end + .4, x), (end + 1.4, 440), (T, 440)]

    css = [f".a{{animation-duration:{n(T)}s;animation-iteration-count:infinite;animation-timing-function:linear}}.s{{animation-timing-function:step-end}}",
           f"@keyframes f{{50%{{opacity:0}}}}@keyframes h{{0%{{opacity:0}}50%{{opacity:1}}}}"
           f".f{{animation:f {beat * 2}s step-end infinite}}.h{{opacity:0;animation:h {beat * 2}s step-end infinite}}"]
    walk = [(k * beat, f"transform:translate({march(k * beat + .001)}px,0)") for k in range(2 * hops)]
    css.append(keyframes("m", walk + [(laps, walk[0][1])], laps))
    css.append(f".m{{animation:m {n(laps)}s step-end infinite}}")
    defs = "".join(f'<path id="{k}{i}" d="{pixels(rows, S)}"/>' for k, v in SPRITES.items() for i, rows in enumerate(v))
    defs += f'<path id="x" d="{pixels(["#..#.#..#", ".#..#..#.", "..#...#..", "##.....##", "..#...#..", ".#..#..#.", "#..#.#..#", "........."], S)}"/>'
    rng = random.Random(9)
    stars = "".join(f"M{rng.randrange(W)} {rng.randrange(H)}h0" for _ in range(70))
    body = [f'<defs>{defs}</defs><rect width="{W}" height="{H}" rx="14" fill="{NAVY}"/>'
            f'<path d="{stars}" stroke="#4a5190" stroke-width="1.8" stroke-linecap="round"/>'
            f'<path d="M24 224H{W - 24}" stroke="{GREEN}" stroke-width="2" stroke-linecap="round"/>',
            f'<g class="m" transform="translate({left} 0)">']
    for (c, r), hit in dead.items():
        kind, colour = kinds[r]
        i = f"{c}_{r}"
        css.append(keyframes(f"i{i}", [(0, "opacity:1"), (hit, "opacity:0"), (T, "opacity:0")], T))
        css.append(keyframes(f"x{i}", [(0, "opacity:0"), (hit, "opacity:1"), (hit + .16, "opacity:0"), (T, "opacity:0")], T))
        body.append(f'<g transform="translate({c * GX} {TOP + r * GY})" fill="{colour}"><g class="a s" style="animation-name:i{i}">'
                    f'<use href="#{kind}0" class="f"/><use href="#{kind}1" class="h"/></g>'
                    f'<use href="#x" class="a s" style="animation-name:x{i}" opacity="0"/></g>')
    body.append("</g>")
    for k, (fire, hit, sx, y) in enumerate(shots):
        a, b = f"transform:translate({n(sx)}px,{ship_y - 14}px)", f"transform:translate({n(sx)}px,{n(y)}px)"
        css.append(keyframes(f"z{k}", [(0, a + ";opacity:0"), (fire, a + ";opacity:0"), (fire, a + ";opacity:1"), (hit, b + ";opacity:1"), (hit, b + ";opacity:0"), (T, b + ";opacity:0")], T))
        body.append(f'<rect class="a" style="animation-name:z{k}" x="-1.5" y="-6" width="3" height="11" rx="1.5" fill="{CREAM}" opacity="0"/>')
    css.append(keyframes("ship", [(a, f"transform:translate({n(b)}px,{ship_y}px)") for a, b in ship], T))
    gun = pixels([".....#.....", "....###....", "....###....", ".#########.", "###########", "###########", "###########", "..........."], S)
    body.append(f'<g class="a" style="animation-name:ship" transform="translate(440 {ship_y})"><path fill="{CREAM}" d="{gun}"/></g>')
    save("invaders.svg", svg(W, H, "Space Invaders: a small ship clears five rows of invaders", "".join(css), "".join(body)))


# ---------- Game covers, 480 x 270 ----------

def cover_blocky():
    """A real round of match-3: swaps, clears, gravity and chains are simulated, then baked."""
    N, P, S, X0, Y0 = 6, 38, 35, 230, 21
    rng = random.Random(23)
    grid, tracks = {}, []

    def spawn(c, r, k, t=None, fall=0):
        tracks.append({"k": k, "pts": [(0, c, r, 1)] if t is None else [(0, c, r - fall, 0), (t, c, r - fall, 0), (t, c, r - fall, 1)]})
        grid[c, r] = len(tracks) - 1

    def matches():
        kind = {p: tracks[i]["k"] for p, i in grid.items()}
        hit = set()
        for (c, r), k in kind.items():
            for dc, dr in ((1, 0), (0, 1)):
                run = [(c + dc * j, r + dr * j) for j in range(3)]
                if all(kind.get(p) == k for p in run):
                    hit |= set(run)
        return hit

    def go(i, t0, t1, c, r):
        pts = tracks[i]["pts"]
        pts += [(t0, *pts[-1][1:]), (t1, c, r, 1)]

    for r in range(N):
        for c in range(N):
            spawn(c, r, 0)
            while True:
                tracks[-1]["k"] = rng.randrange(5)
                if not matches():
                    break
    t = 1.0
    for turn in range(9):
        options = []
        for a in list(grid):
            for d in ((1, 0), (0, 1), (1, 1), (1, -1)):
                b = (a[0] + d[0], a[1] + d[1])
                if b in grid:
                    grid[a], grid[b] = grid[b], grid[a]
                    if matches():
                        options.append((a, b))
                    grid[a], grid[b] = grid[b], grid[a]
        if not options:
            break
        a, b = rng.choice(options)
        grid[a], grid[b] = grid[b], grid[a]
        go(grid[a], t, t + .28, *a)
        go(grid[b], t, t + .28, *b)
        t += .42
        while hit := matches():
            for p in hit:
                pts = tracks[grid[p]]["pts"]
                pts += [(t, *p, 1), (t + .22, *p, 0)]
                del grid[p]
            t += .26
            for c in range(N):
                gap = 0
                for r in reversed(range(N)):
                    if (c, r) not in grid:
                        gap += 1
                    elif gap:
                        i = grid.pop((c, r))
                        grid[c, r + gap] = i
                        go(i, t, t + .3, c, r + gap)
                for r in range(gap):
                    spawn(c, r, rng.randrange(5), t, gap)
                    go(len(tracks) - 1, t, t + .3, c, r)
            t += .42
        t += .55
    T = t + .8

    css = [f".a{{animation-duration:{n(T)}s;animation-iteration-count:infinite;animation-timing-function:ease-in-out}}",
           keyframes("o", [(0, "opacity:0"), (.35, "opacity:1"), (T - .35, "opacity:1"), (T, "opacity:0")], T)]
    defs = "".join(f'<g id="b{i}" transform="translate({-S / 2} {-S / 2})">{block(c, S)}</g>' for i, c in enumerate(BLOCKS))
    slots = "".join(f'<rect x="{X0 + c * P + 1.5}" y="{Y0 + r * P + 1.5}" width="{S}" height="{S}" rx="5"/>' for r in range(N) for c in range(N))
    body = [f'<defs>{defs}<clipPath id="c"><rect x="{X0}" y="{Y0}" width="{N * P}" height="{N * P}"/></clipPath></defs>'
            f'<rect width="480" height="270" fill="{NAVY}"/><rect x="{X0 - 6}" y="{Y0 - 6}" width="{N * P + 12}" height="{N * P + 12}" rx="10" fill="#1f2448"/>'
            f'<g fill="{SLOT}">{slots}</g><g clip-path="url(#c)"><g class="a" style="animation-name:o">']
    for i, tr in enumerate(tracks):
        def at(c, r, s):
            return f"translate({n(X0 + (c + .5) * P)}px,{n(Y0 + (r + .5) * P)}px) scale({s})"
        use = f'<use href="#b{tr["k"]}"/>'
        _, c, r, s = tr["pts"][0]
        attr = f'transform="{at(c, r, s).replace("px", "")}"'
        if len(tr["pts"]) > 1:
            css.append(keyframes(f"k{i}", [(q[0], f"transform:{at(*q[1:])}") for q in tr["pts"]] + [(T, f"transform:{at(*tr['pts'][-1][1:])}")], T))
            body.append(f'<g class="a" style="animation-name:k{i}" {attr}>{use}</g>')
        else:
            body.append(f"<g {attr}>{use}</g>")
    body.append("</g></g>")
    body.append(text("Blocky", 26, 140, 54, CREAM))
    body.append(text("Every move counts.", 28, 170, 17, MUTED))
    save("cover-blocky.svg", svg(480, 270, "Blocky, a match-3 puzzle game", "".join(css), "".join(body)))


def jigsaw(s, top, right, bottom, left):
    """Outline of one piece, top left at 0,0. Each side: 1 tab, -1 hole, 0 flat."""
    def side(ox, oy, ux, uy, k):
        def p(a, b):
            return f"{n(ox + s * (ux * a + uy * b * k))} {n(oy + s * (uy * a - ux * b * k))}"
        bump = f"L{p(.4, 0)}C{p(.46, .05)} {p(.3, .22)} {p(.5, .22)}C{p(.7, .22)} {p(.54, .05)} {p(.6, 0)}" if k else ""
        return bump + f"L{p(1, 0)}"
    return "M0 0" + side(0, 0, 1, 0, top) + side(s, 0, 0, 1, right) + side(s, s, -1, 0, bottom) + side(0, s, 0, -1, left) + "Z"


def cover_piece_together():
    """The rule of the game: a partner's piece is a grey silhouette until it lands in the right cell."""
    COLS, ROWS_, S, X0, Y0, T = 4, 2, 72, 40, 90, 11
    rng = random.Random(2)
    v = {(c, r): rng.choice((1, -1)) for c in range(COLS - 1) for r in range(ROWS_)}
    h = {c: rng.choice((1, -1)) for c in range(COLS)}

    def outline(c, r):
        return jigsaw(S, -h[c] if r else 0, v.get((c, r), 0), 0 if r else h[c], -v[c - 1, r] if c else 0)

    W, H = COLS * S, ROWS_ * S
    flowers = "".join(f'<circle cx="{rng.randrange(8, W - 8)}" cy="{rng.randrange(100, H - 4)}" r="2.6" fill="{rng.choice(("#fff", "#ffd4e2", "#ffe38a"))}"/>' for _ in range(26))
    scene = (f'<g id="p"><rect x="-20" y="-20" width="{W + 40}" height="{H + 40}" fill="#8fc7f5"/>'
             '<g fill="#fff"><circle cx="58" cy="40" r="15"/><circle cx="78" cy="34" r="19"/><circle cx="100" cy="42" r="13"/><rect x="46" y="40" width="66" height="15" rx="7"/>'
             '<circle cx="206" cy="30" r="12"/><circle cx="222" cy="25" r="15"/><circle cx="240" cy="32" r="10"/><rect x="196" y="29" width="54" height="13" rx="6"/></g>'
             f'<path d="M-20 92Q40 56 110 82T230 70T320 84V170H-20Z" fill="#7dbb6b"/><path d="M-20 110Q60 84 150 104T320 98V170H-20Z" fill="#9ad47f"/>{flowers}'
             '<g fill="#fff"><ellipse cx="166" cy="116" rx="15" ry="12"/><circle cx="152" cy="103" r="9"/><ellipse cx="148" cy="89" rx="3.2" ry="9"/><ellipse cx="156" cy="88" rx="3.2" ry="9"/><circle cx="181" cy="114" r="5"/></g>'
             '<circle cx="149" cy="102" r="1.5" fill="#4b3429"/></g>')
    placed = [(0, 0), (1, 0), (2, 0), (1, 1), (0, 1)]
    clips = "".join(f'<clipPath id="k{c}{r}"><path d="{outline(c, r)}"/></clipPath>' for c in range(COLS) for r in range(ROWS_))

    def piece(c, r):
        return (f'<g clip-path="url(#k{c}{r})"><use href="#p" x="{-c * S}" y="{-r * S}"/></g>'
                f'<path d="{outline(c, r)}" fill="none" stroke="#4b3429" stroke-opacity=".45" stroke-width="1.5"/>')

    def home(c, r):
        return X0 + c * S, Y0 + r * S

    planks = "".join(f'<rect x="{x}" width="2" height="270" fill="#4d2c1a"/>' for x in (14, 110, 206, 354, 468))
    grid = "".join(f"M{X0 + c * S} {Y0}v{H}" for c in range(1, COLS)) + f"M{X0} {Y0 + S}h{W}"
    css = [f".a{{animation-duration:{T}s;animation-iteration-count:infinite;animation-timing-function:ease-in-out}}"]
    body = [f"<defs>{scene}{clips}</defs>"
            f'<rect width="480" height="270" fill="#6b4128"/>{planks}'
            f'<rect x="{X0 - 9}" y="{Y0 - 6}" width="{W + 18}" height="{H + 18}" rx="10" fill="#3c2013"/>'
            f'<rect x="{X0 - 9}" y="{Y0 - 9}" width="{W + 18}" height="{H + 18}" rx="10" fill="#b0683a"/>'
            f'<rect x="{X0}" y="{Y0}" width="{W}" height="{H}" fill="#eaf5dc"/><path d="{grid}" stroke="#c9d8b4" stroke-width="1.5"/>']
    for c, r in placed:
        x, y = home(c, r)
        body.append(f'<g transform="translate({x} {y})">{piece(c, r)}</g>')

    def moving(i, c, r, start, shown, t0, t1, label, hidden):
        x, y = home(c, r)
        a, b = f"transform:translate({start[0]}px,{start[1]}px)", f"transform:translate({x}px,{y}px)"
        css.append(keyframes(f"v{i}", [(0, a + ";opacity:0"), (shown, a + ";opacity:0"), (shown + .3, a + ";opacity:1"), (t0, a + ";opacity:1"), (t1, b + ";opacity:1"), (T - .5, b + ";opacity:1"), (T - .1, b + ";opacity:0"), (T, a + ";opacity:0")], T))
        css.append(keyframes(f"n{i}", [(0, "opacity:1"), (t1 + .1, "opacity:1"), (t1 + .3, "opacity:0"), (T, "opacity:0")], T))
        cover = f'<path class="a" style="animation-name:n{i}" d="{outline(c, r)}" fill="#8f8f8f" stroke="#6f6f6f" stroke-width="1.5"/>' if hidden else ""
        w = text_width(label, 13) + 14
        tag = (f'<g class="a" style="animation-name:n{i}"><path d="M34 32l0 19 5-5 8 0z" fill="#17110d" stroke="#fff" stroke-width="1"/>'
               f'<rect x="{n(38 - w / 2)}" y="54" width="{n(w)}" height="20" rx="3" fill="#17110d"/>{text(label, 38, 68.5, 13, "#fff", "middle")}</g>')
        body.append(f'<g class="a" style="animation-name:v{i}" transform="translate({start[0]} {start[1]})">{piece(c, r)}{cover}{tag}</g>')

    moving(0, 2, 1, (376, 172), .1, 1.2, 2.9, "you", False)
    moving(1, 3, 1, (376, 44), .5, 3.7, 5.3, "partner", True)
    moving(2, 3, 0, (376, 172), 5.6, 6.6, 8.1, "partner", True)
    body.insert(1, text("Piece Together", X0 - 6, 59, 41, "#3c2013") + text("Piece Together", X0 - 6, 56, 41, "#fdf3dc"))
    save("cover-piece-together.svg", svg(480, 270, "Piece Together, a two-player co-op jigsaw", "".join(css), "".join(body)))


def cover_artha():
    """Colours come from the game's own 'hangat' UI theme."""
    ink, plate, surface, wall = "#2b211c", "#4b3429", "#fff8ef", "#eed9c4"
    wood, wood_dark, sky, sky_dark = "#a8733f", "#7d5230", "#7f8fd8", "#6676c4"
    mint, mint_dark, lavender, lavender_dark, butter, rust = "#a9d8c7", "#86bfaa", "#c7b5df", "#a996c9", "#ebc77a", "#b8432f"
    line = f'stroke="{ink}" stroke-width="3" stroke-linejoin="round"'
    T = 6
    css = [f".a{{animation-duration:{T}s;animation-iteration-count:infinite;animation-timing-function:ease-in-out}}",
           keyframes("p0", [(0, "transform:translateY(0)"), (.6, "transform:translateY(-4px)"), (2.6, "transform:translateY(-4px)"), (3, "transform:translateY(0)"), (T, "transform:translateY(0)")], T),
           keyframes("p1", [(0, "transform:translateY(0)"), (3, "transform:translateY(0)"), (3.4, "transform:translateY(-4px)"), (5.5, "transform:translateY(-4px)"), (T, "transform:translateY(0)")], T),
           "@keyframes tw{50%{opacity:.35}}.tw{animation:tw 3.2s ease-in-out infinite}"]
    stars = "".join(f'<circle class="tw" style="animation-delay:-{d}s" cx="{x}" cy="{y}" r="{r}" fill="#fff"/>'
                    for x, y, r, d in ((318, 52, 2, 0), (352, 44, 1.6, 1), (344, 82, 2, 2), (402, 88, 1.6, .5), (374, 66, 1.4, 1.6)))

    def pill(i, x, y, w, face, low, label):
        return (f'<g class="a" style="animation-name:p{i}"><rect x="{x}" y="{y + 6}" width="{w}" height="40" rx="20" fill="{plate}"/>'
                f'<rect x="{x}" y="{y}" width="{w}" height="40" rx="20" fill="{low}" {line}/>'
                f'<rect x="{x + 3}" y="{y + 3}" width="{w - 6}" height="29" rx="14.5" fill="{face}"/>'
                f'{text(label, x + w / 2, y + 26, 19, ink, "middle")}</g>')

    body = [
        f'<rect width="480" height="270" fill="{wall}"/><rect y="206" width="480" height="64" fill="{wood}"/><path d="M0 206H480M0 228H480M0 250H480M120 206v22M300 206v22M210 228v22M400 228v22M90 250v20M330 250v20" stroke="{wood_dark}" stroke-width="2"/>',
        # window with curtains
        f'<rect x="292" y="24" width="140" height="106" rx="8" fill="{sky}" {line}/><path d="M294 100q34-20 68-6t68-8v36q0 6-6 6H300q-6 0-6-6z" fill="{sky_dark}"/>',
        f'<circle cx="398" cy="56" r="15" fill="{butter}"/><circle cx="391" cy="51" r="13" fill="{sky}"/>{stars}<path d="M362 24v106M292 78h140" stroke="{surface}" stroke-width="5"/><rect x="292" y="24" width="140" height="106" rx="8" fill="none" {line}/>',
        f'<path d="M280 18h38q4 60-20 122h-18z" fill="{lavender}" {line}/><path d="M444 18h-38q-4 60 20 122h18z" fill="{lavender}" {line}/><path d="M294 22q2 50-6 112M430 22q-2 50 6 112" stroke="{lavender_dark}" stroke-width="3" fill="none"/>',
        f'<path d="M270 17H454" stroke="{ink}" stroke-width="7" stroke-linecap="round"/><path d="M270 17H454" stroke="{wood}" stroke-width="3" stroke-linecap="round"/>',
        # bed
        f'<rect x="250" y="160" width="14" height="78" rx="5" fill="{wood}" {line}/><rect x="462" y="146" width="14" height="92" rx="5" fill="{wood}" {line}/><rect x="256" y="200" width="212" height="26" rx="5" fill="{wood}" {line}/>'
        f'<rect x="262" y="180" width="202" height="28" rx="10" fill="{surface}" {line}/><rect x="414" y="166" width="46" height="22" rx="10" fill="{surface}" {line}/><path d="M262 184q0-10 10-10h122q10 0 10 10v28H262z" fill="{rust}" {line}/><path d="M384 176v34" stroke="#8c2f21" stroke-width="5"/>',
        # title
        text("Artha", 30, 108, 82, ink, attrs=f'stroke="{ink}" stroke-width="150" stroke-linejoin="round"'),
        text("Artha", 30, 104, 82, butter, attrs=f'stroke="{ink}" stroke-width="80" stroke-linejoin="round" paint-order="stroke"'),
        text("Seandainya Saja", 32, 143, 25, ink),
        pill(0, 30, 176, 82, mint, mint_dark, "Tidur"),
        pill(1, 120, 176, 118, surface, "#eed9c4", "Nanti dulu"),
    ]
    save("cover-artha.svg", svg(480, 270, "Artha: Seandainya Saja, a branching visual novel", "".join(css), "".join(body)))


def buttons():
    ink = "#12152b"
    for name, label, colour in (("play", "Play Blocky", YELLOW), ("email", "Email me", GREEN), ("itch", "itch.io", RED), ("linkedin", "LinkedIn", BLUE)):
        w = round(text_width(label, 19) + 44)
        body = (f'<rect width="{w}" height="46" rx="10" fill="{shade(colour, -.38)}"/><rect x="3" y="3" width="{w - 6}" height="36" rx="7.5" fill="{colour}"/>'
                + text(label, w / 2, 27.5, 19, ink, "middle"))
        save(f"button-{name}.svg", svg(w, 46, label, "", body))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "pacman":
        pacman(os.environ.get("GITHUB_REPOSITORY_OWNER") or "barnimd")
    elif what == "art":
        for draw in (header, invaders, cover_blocky, cover_piece_together, cover_artha, buttons):
            draw()
    else:
        raise SystemExit(__doc__)
