# MINI-DOOM for TI-84 Evo (Python) - fast ti_draw renderer
# Only redraws what changed, so no double buffering is needed.
# Enemies: idle until they see/hear you, path around walls, wind up attacks.
# First run: you press a key for LEFT / RIGHT / UP / DOWN / FIRE / QUIT.
from ti_draw import *
from ti_system import *
from math import sin, cos, sqrt

try:
    from time import monotonic as clock
except Exception:
    clock = None

# ---------------------------------------------------------------- settings
SW, SH = 320, 210            # screen size (auto-detected if the Evo reports it)
try:
    d_ = get_screen_dim()
    if d_[0] > 100 and d_[1] > 100:
        SW, SH = int(d_[0]), int(d_[1])
except Exception:
    pass

COLS = 40                    # wall columns: 40 = fast, 64 = prettier but slower
STEP = 0.3                   # walk distance per key press
TURN = 0.2                   # turn angle per key press
ESPD = 1.3                   # enemy speed (cells per second)
HH = 44                      # HUD height
VH = (SH - HH) // 2 * 2      # 3D view height
CW = SW // COLS
PLN = 0.66                   # camera plane (field of view)
MW = 16

MAP = [
    "################",
    "#..............#",
    "#..##....##....#",
    "#..#......#....#",
    "#..............#",
    "#.....TTTT.....#",
    "#.....T..T.....#",
    "#.............##",
    "#..##..........#",
    "#..#.....##....#",
    "#........#.....#",
    "#...TTTT.......#",
    "#..............#",
    "#.....##...##..#",
    "#..............#",
    "################",
]
MS = "".join(MAP)
CAM = [2.0 * (c + 0.5) / COLS - 1.0 for c in range(COLS)]

# wall colours: key = type*16 + side*8 + shade level
WCOL = []
for key_ in range(32):
    f_ = 1.0 - (key_ % 8) * 0.1
    if (key_ // 8) % 2:
        f_ *= 0.75
    b_ = (70, 100, 140) if key_ // 16 else (175, 75, 52)
    WCOL.append((int(b_[0] * f_), int(b_[1] * f_), int(b_[2] * f_)))

# background bands (3 ceiling, 3 floor)
BANDS = []
for i_ in range(3):
    BANDS.append((VH // 2 * i_ // 3, VH // 2 * (i_ + 1) // 3,
                  (16 + i_ * 6, 16 + i_ * 6, 30 + i_ * 8)))
for i_ in range(3):
    BANDS.append((VH // 2 + VH // 2 * i_ // 3, VH // 2 + VH // 2 * (i_ + 1) // 3,
                  (28 + i_ * 12, 22 + i_ * 9, 18 + i_ * 7)))

OV = set()                   # columns under the gun / crosshair
for c_ in range(COLS):
    if (c_ + 1) * CW > SW // 2 - 26 and c_ * CW < SW // 2 + 26:
        OV.add(c_)
EDG = set()                  # columns under the red damage edges
for c_ in range(COLS):
    if c_ * CW < 6 or (c_ + 1) * CW > SW - 6:
        EDG.add(c_)

# -------------------------------------------------------------------- state
px = py = pa = 0.0
cdx, cdy, plx, ply = 1.0, 0.0, 0.0, PLN
hp = ammo = kills = 0
dmg = flash = 0.0
enemies = []
items = []
zb = [99.0] * COLS
N = [None] * COLS            # wall of each column for this frame
P = [None] * COLS            # wall of each column currently on screen
spr_on = set()               # columns that may hold sprite pixels
prevspr = {}
last_pose = None
flash_p = dmg_p = False
hudbg = True
hp_p = am_p = ki_p = fc_p = None
mm_prev = None
bind = {}

# enemy types: speed x, hp, ranged?, windup s, cooldown s, pain chance, damage
ET = [(1.0, 3, 1, 0.55, 1.4, 0.6, 6),     # grunt: keeps range, strafes, shoots
      (2.0, 2, 0, 0.30, 0.8, 0.4, 9),     # charger: fast melee rusher
      (0.8, 6, 1, 0.90, 1.8, 0.25, 12)]   # brute: slow, tanky, hits hard
# colours per type: body, skin, legs
PAL = (((130, 55, 35), (175, 95, 60), (65, 30, 20)),
       ((70, 120, 40), (110, 170, 60), (35, 60, 20)),
       ((90, 60, 130), (140, 100, 180), (45, 30, 70)))
# enemy slots: 0 x, 1 y, 2 hp, 3 hurt timer, 4 attack cooldown,
# 5 state (0 idle, 1 chase, 2 aiming, 3 pain), 6 timer, 7 type, 8 strafe dir,
# 9/10 aim-start player pos (or idle walk dir), 11 sees player, 12 sight timer
rs = 4242
DIST = [999] * 256
dcell = -1


def rnd():
    global rs
    rs = (rs * 75 + 74) % 65537
    return rs / 65537


def mk(x, y, t):
    return [x, y, ET[t][1], 0.0, 0.5 + rnd(), 0, rnd() * 2, t,
            1 if rnd() < 0.5 else -1, 0.0, 0.0, False, 0.0]


def reset():
    global px, py, pa, hp, ammo, kills, dmg, flash, enemies, items, dcell
    px, py, pa = 2.5, 2.5, 0.0
    hp, ammo, kills, dmg, flash = 100, 40, 0, 0.0, 0.0
    dcell = -1
    enemies = [mk(12.5, 3.5, 0), mk(13.5, 10.5, 2), mk(8.5, 13.5, 1),
               mk(5.5, 9.5, 0), mk(11.5, 7.5, 1)]
    # x, y, kind (1 = ammo, 2 = medkit), alive
    items = [[7.5, 2.5, 1, 1], [14.0, 13.5, 2, 1], [3.5, 13.5, 1, 1],
             [9.5, 6.5, 2, 1], [13.5, 6.0, 1, 1]]


def invalidate():
    # forget what is on screen so the next render() repaints everything
    global P, spr_on, prevspr, last_pose, flash_p, dmg_p, hudbg
    global hp_p, am_p, ki_p, fc_p, mm_prev
    P = [None] * COLS
    spr_on = set()
    prevspr = {}
    last_pose = None
    flash_p = dmg_p = False
    hudbg = True
    hp_p = am_p = ki_p = fc_p = None
    mm_prev = None


# ------------------------------------------------------------------ helpers
def rawk():
    # non-blocking key read: get_key(0) first, plain get_key() as a fallback
    try:
        k = get_key(0)
    except Exception:
        try:
            k = get_key()
        except Exception:
            return None
    if isinstance(k, (list, tuple)):
        k = k[0] if k else None
    if k is None or k == "" or k == 0 or k == -1:
        return None
    return k


def frect(x, y, w, h):
    # clipped to the screen; never sends ti_draw an empty/negative rectangle
    if x < 0:
        w += x
        x = 0
    if y < 0:
        h += y
        y = 0
    if x + w > SW:
        w = SW - x
    if y + h > SH:
        h = SH - y
    if w > 0 and h > 0:
        try:
            fill_rect(x, y, w, h)
        except Exception:
            pass


def vrect(x, y, w, h):
    # same, but clipped to the 3D view so sprites never cover the HUD
    if x < 0:
        w += x
        x = 0
    if y < 0:
        h += y
        y = 0
    if x + w > SW:
        w = SW - x
    if y + h > VH:
        h = VH - y
    if w > 0 and h > 0:
        try:
            fill_rect(x, y, w, h)
        except Exception:
            pass


def solid(x, y):
    return MS[int(y) * MW + int(x)] != "."


def los(x0, y0, x1, y1):
    dx = x1 - x0
    dy = y1 - y0
    n = int(sqrt(dx * dx + dy * dy) * 3) + 1
    for i in range(1, n):
        t = i / n
        if MS[int(y0 + dy * t) * MW + int(x0 + dx * t)] != ".":
            return False
    return True


# -------------------------------------------------------------- raycasting
def scan():
    global cdx, cdy, plx, ply
    cdx = cos(pa)
    cdy = sin(pa)
    plx = -cdy * PLN
    ply = cdx * PLN
    ix0 = int(px)
    iy0 = int(py)
    fx = px - ix0
    fy = py - iy0
    ms = MS
    for c in range(COLS):
        cam = CAM[c]
        rx = cdx + plx * cam
        ry = cdy + ply * cam
        ix = ix0
        iy = iy0
        ddx = abs(1 / rx) if rx else 1e9
        ddy = abs(1 / ry) if ry else 1e9
        if rx < 0:
            sx = -1
            sdx = fx * ddx
        else:
            sx = 1
            sdx = (1 - fx) * ddx
        if ry < 0:
            sy = -1
            sdy = fy * ddy
        else:
            sy = 1
            sdy = (1 - fy) * ddy
        while True:
            if sdx < sdy:
                sdx += ddx
                ix += sx
                side = 0
            else:
                sdy += ddy
                iy += sy
                side = 1
            t = ms[iy * MW + ix]
            if t != ".":
                break
        d = (sdx - ddx) if side == 0 else (sdy - ddy)
        if d < 0.1:
            d = 0.1
        zb[c] = d
        h = int(VH / d) & ~1
        if h > VH:
            h = VH
        lv = int(d * 0.9)
        if lv > 7:
            lv = 7
        N[c] = ((VH - h) // 2, h, (16 if t == "T" else 0) + side * 8 + lv)


# ----------------------------------------------------------------- drawing
def bgstrip(x, w, y0, y1):
    for b in BANDS:
        if y1 > b[0] and y0 < b[1]:
            ya = y0 if y0 > b[0] else b[0]
            yb = y1 if y1 < b[1] else b[1]
            set_color(b[2][0], b[2][1], b[2][2])
            vrect(x, ya, w, yb - ya)


def wallrun(x, w, top, h, key):
    r, g, b = WCOL[key]
    set_color(r, g, b)
    vrect(x, top, w, h)
    if h >= 30:                              # brick / panel seams
        set_color(r * 6 // 10, g * 6 // 10, b * 6 // 10)
        vrect(x, top + h // 3, w, 1)
        vrect(x, top + 2 * h // 3, w, 1)


def draw_enemy(cx, fl, sz, f, flag):
    hurt = flag & 1
    pal = PAL[(flag >> 1) & 3]
    aim = flag & 8
    u = sz // 8 + 1
    top = fl - 8 * u
    if hurt:
        body = skin = (255, 255, 255)
        leg = (200, 200, 200)
        eye = (255, 0, 0)
    else:
        b = pal[0]
        k = pal[1]
        l = pal[2]
        body = (int(b[0] * f), int(b[1] * f), int(b[2] * f))
        skin = (int(k[0] * f), int(k[1] * f), int(k[2] * f))
        leg = (int(l[0] * f), int(l[1] * f), int(l[2] * f))
        eye = (255, 40, 40) if aim else (255, 230, 40)
    set_color(leg[0], leg[1], leg[2])
    vrect(cx - 2 * u, top + 5 * u, u, 3 * u)
    vrect(cx + u, top + 5 * u, u, 3 * u)
    set_color(skin[0], skin[1], skin[2])
    vrect(cx - 3 * u, top + 2 * u, 6 * u, 2 * u)
    set_color(body[0], body[1], body[2])
    vrect(cx - 2 * u, top + 2 * u, 4 * u, 3 * u)
    set_color(skin[0], skin[1], skin[2])
    vrect(cx - u, top, 2 * u, 2 * u)
    set_color(eye[0], eye[1], eye[2])
    e1 = u // 2 + 1 + (1 if aim else 0)
    vrect(cx - u + 1, top + u // 2, e1, e1)
    vrect(cx + u - e1 - 1, top + u // 2, e1, e1)


def draw_item(cx, fl, s, f, kind):
    if kind == 1:
        set_color(int(220 * f), int(180 * f), 0)
        vrect(cx - s, fl - s, 2 * s, s)
        set_color(int(90 * f), int(70 * f), 0)
        vrect(cx - s, fl - s, 2 * s, 1)
        vrect(cx - s, fl - s // 2, 2 * s, 1)
    else:
        set_color(int(235 * f), int(235 * f), int(235 * f))
        vrect(cx - s, fl - s, 2 * s, s)
        set_color(int(200 * f), 0, 0)
        vrect(cx - s // 4 - 1, fl - s + 1, s // 2 + 2, s - 2)
        vrect(cx - s + 2, fl - s // 2 - s // 6 - 1, 2 * s - 4, s // 3 + 2)


def addspr(out, key, kind, x, y, flag):
    rx = x - px
    ry = y - py
    ty = cdx * rx + cdy * ry
    if ty < 0.3:
        return
    tx = (cdx * ry - cdy * rx) / PLN
    sc = int(SW / 2 * (1 + tx / ty))
    if kind == 0:
        tp = (flag >> 1) & 3
        sz = int(VH / ty * (1.0 if tp == 2 else (0.7 if tp == 1 else 0.8)))
        half = 3 * (sz // 8 + 1)
    else:
        sz = max(3, int(VH / ty * 0.28))
        half = sz
    c0 = (sc - half) // CW
    c1 = (sc + half) // CW
    if c0 < 0:
        c0 = 0
    if c1 > COLS - 1:
        c1 = COLS - 1
    if c0 > c1:
        return
    cc = sc // CW
    if cc < 0:
        cc = 0
    if cc > COLS - 1:
        cc = COLS - 1
    if zb[cc] < ty:
        return
    out.append((ty, key, kind, sc, sz, c0, c1, flag + 16 * min(7, int(ty * 0.9))))


def sprites():
    out = []
    for i in range(len(enemies)):
        e = enemies[i]
        if e[2] > 0:
            addspr(out, i, 0, e[0], e[1], (1 if e[3] > 0 else 0) + e[7] * 2 + (8 if e[5] == 2 else 0))
    for j in range(len(items)):
        it = items[j]
        if it[3]:
            addspr(out, 100 + j, it[2], it[0], it[1], 0)
    out.sort(key=lambda s: -s[0])
    return out


def drawspr(s):
    ty = s[0]
    fl = VH // 2 + int(VH / ty / 2)
    f = 1.0 - (s[7] >> 4) * 0.09              # shade band is part of the redraw signature
    if s[2] == 0:
        draw_enemy(s[3], fl, s[4], f, s[7])
    else:
        draw_item(s[3], fl, s[4], f, s[2])


def draw_gun(fl):
    cx = SW // 2
    y = VH - 54
    if fl:
        set_color(255, 200, 40)
        frect(cx - 14, y - 16, 28, 18)
        set_color(255, 255, 200)
        frect(cx - 7, y - 12, 14, 10)
    set_color(40, 40, 45)
    frect(cx - 18, y + 28, 36, 26)
    set_color(70, 70, 75)
    frect(cx - 7, y, 14, 54)
    set_color(115, 115, 125)
    frect(cx - 5, y + 3, 3, 51)
    set_color(120, 80, 40)
    frect(cx - 10, y + 42, 20, 12)
    set_color(0, 0, 0)
    frect(cx - 1, y - 3, 2, 5)
    set_color(255, 255, 255)                 # crosshair
    m = VH // 2
    frect(cx - 1, m - 8, 2, 5)
    frect(cx - 1, m + 4, 2, 5)
    frect(cx - 8, m - 1, 5, 2)
    frect(cx + 4, m - 1, 5, 2)


def render():
    global last_pose, flash_p, dmg_p, prevspr
    pose = (px, py, pa)
    if pose != last_pose:
        scan()
        last_pose = pose
    S = sprites()
    F = set()
    cur = {}
    for s in S:
        cur[s[1]] = (s[3], s[4], s[7])
    for k in prevspr:
        o = prevspr[k]
        if cur.get(k) != o[0]:
            F.update(range(o[1], o[2] + 1))   # erase where it used to be
    fl = flash > 0
    dm = dmg > 0
    if flash_p and not fl:
        F.update(OV)
    if dmg_p and not dm:
        F.update(EDG)

    # 1. repaint wall columns that changed, merging identical neighbours
    runs = []
    for c in range(COLS):
        n = N[c]
        p = P[c]
        if n == p and c not in F:
            continue
        old = None if (p is None or c in F or c in spr_on) else p
        if runs and runs[-1][1] == c - 1 and runs[-1][2] == n and runs[-1][3] == old:
            runs[-1][1] = c
        else:
            runs.append([c, c, n, old])
    R = set()
    for r in runs:
        c0 = r[0]
        c1 = r[1]
        top, h, key = r[2]
        old = r[3]
        x = c0 * CW
        w = (SW - x) if c1 == COLS - 1 else (c1 + 1) * CW - x
        if old is None:
            if top > 0:
                bgstrip(x, w, 0, top)
            if top + h < VH:
                bgstrip(x, w, top + h, VH)
        else:
            ob = old[0] + old[1]
            if top > old[0]:
                bgstrip(x, w, old[0], top)
            if top + h < ob:
                bgstrip(x, w, top + h, ob)
        wallrun(x, w, top, h, key)
        for c in range(c0, c1 + 1):
            P[c] = r[2]
            R.add(c)
            spr_on.discard(c)

    # 2. sprites, far to near; redraw if changed or if something under it was repainted
    for s in S:
        sig = (s[3], s[4], s[7])
        o = prevspr.get(s[1])
        need = o is None or o[0] != sig
        if not need:
            for c in range(s[5], s[6] + 1):
                if c in R:
                    need = True
                    break
        if need:
            drawspr(s)
            for c in range(s[5], s[6] + 1):
                R.add(c)
                spr_on.add(c)
    prevspr = {}
    for s in S:
        prevspr[s[1]] = ((s[3], s[4], s[7]), s[5], s[6])

    # 3. gun + crosshair, red damage edges
    ovd = fl or fl != flash_p
    if not ovd:
        for c in OV:
            if c in R:
                ovd = True
                break
    if ovd:
        draw_gun(fl)
        spr_on.update(OV)
    if dm:
        set_color(200, 0, 0)
        frect(0, 0, 6, VH)
        frect(SW - 6, 0, 6, VH)
        spr_on.update(EDG)
    flash_p = fl
    dmg_p = dm
    hud()


# --------------------------------------------------------------------- HUD
def label(x, yb, w, s, r, g, b):
    set_color(45, 45, 50)
    frect(x, yb - 12, w, 14)
    set_color(r, g, b)
    draw_text(x, yb, s)


def draw_face(x, y, tier, hurt):
    set_color(25, 25, 30)
    frect(x, y, 36, 36)
    if tier == 0:
        set_color(150, 150, 150)
    elif hurt:
        set_color(225, 110, 90)
    else:
        set_color(235, 195, 150)
    frect(x + 6, y + 4, 24, 28)
    set_color(50, 80, 50)
    frect(x + 6, y + 4, 24, 6)
    set_color(0, 0, 0)
    if tier == 0:
        frect(x + 9, y + 15, 7, 2)
        frect(x + 20, y + 15, 7, 2)
        frect(x + 12, y + 24, 12, 2)
    else:
        frect(x + 10, y + 14, 5, 4)
        frect(x + 21, y + 14, 5, 4)
        if tier == 3:
            frect(x + 12, y + 25, 12, 2)
            frect(x + 11, y + 23, 2, 2)
            frect(x + 23, y + 23, 2, 2)
        elif tier == 2:
            frect(x + 12, y + 25, 12, 2)
        else:
            frect(x + 12, y + 23, 12, 2)
            frect(x + 11, y + 25, 2, 2)
            frect(x + 23, y + 25, 2, 2)
            set_color(180, 0, 0)
            frect(x + 8, y + 11, 4, 9)


def mm_static():
    ox = SW - 40
    oy = VH + 6
    set_color(0, 0, 0)
    frect(ox - 1, oy - 1, 34, 34)
    for j in range(16):
        i = 0
        while i < 16:
            t = MAP[j][i]
            if t == ".":
                i += 1
                continue
            k = i
            while k < 16 and MAP[j][k] == t:
                k += 1
            if t == "T":
                set_color(80, 100, 140)
            else:
                set_color(150, 70, 50)
            frect(ox + i * 2, oy + j * 2, (k - i) * 2, 2)
            i = k


def mm_update():
    global mm_prev
    ox = SW - 40
    oy = VH + 6
    new = set()
    new.add((int(px), int(py), 1))
    for e in enemies:
        if e[2] > 0:
            new.add((int(e[0]), int(e[1]), 0))
    old = mm_prev if mm_prev is not None else set()
    if new == old:
        return
    erased = set()
    set_color(0, 0, 0)
    for d in old:
        if d not in new:
            frect(ox + d[0] * 2, oy + d[1] * 2, 2, 2)
            erased.add((d[0], d[1]))
    set_color(220, 0, 0)
    for d in new:
        if d[2] == 0 and (d not in old or (d[0], d[1]) in erased):
            frect(ox + d[0] * 2, oy + d[1] * 2, 2, 2)
            erased.add((d[0], d[1]))         # player dot must go on top again
    set_color(80, 255, 80)
    for d in new:
        if d[2] == 1 and (d not in old or (d[0], d[1]) in erased):
            frect(ox + d[0] * 2, oy + d[1] * 2, 2, 2)
    mm_prev = new


def hud():
    global hudbg, hp_p, am_p, ki_p, fc_p, mm_prev
    y = VH
    if hudbg:
        set_color(45, 45, 50)
        frect(0, y, SW, SH - y)
        set_color(120, 120, 130)
        frect(0, y, SW, 2)
        set_color(20, 20, 24)
        frect(0, y + 2, SW, 1)
        label(SW // 2 + 34, y + 15, 80, "KILLS", 255, 255, 255)
        mm_prev = None
        mm_static()
        hudbg = False
    p = hp if hp > 0 else 0
    if p != hp_p:
        label(8, y + 15, 110, "HEALTH " + str(p), 255, 255, 255)
        set_color(10, 10, 10)
        frect(8, y + 18, 104, 10)
        if p > 60:
            set_color(40, 200, 60)
        elif p > 30:
            set_color(230, 190, 20)
        else:
            set_color(220, 30, 30)
        if p > 0:
            frect(10, y + 20, p, 6)
        hp_p = p
    if ammo != am_p:
        label(8, y + 42, 110, "AMMO " + str(ammo), 255, 200, 40)
        am_p = ammo
    if kills != ki_p:
        label(SW // 2 + 34, y + 34, 80, str(kills) + " / " + str(len(enemies)), 255, 200, 40)
        ki_p = kills
    tier = 0 if hp <= 0 else (3 if hp > 60 else (2 if hp > 30 else 1))
    fk = (tier, 1 if dmg > 0.1 else 0)
    if fk != fc_p:
        draw_face(SW // 2 - 18, y + 4, fk[0], fk[1])
        fc_p = fk
    mm_update()


# ------------------------------------------------------------------- logic
def wake(e):
    # this enemy notices you, and so do idle allies close by
    if e[5] == 0:
        e[5] = 1
    e[6] = 0.3
    for o in enemies:
        if o[2] > 0 and o[5] == 0:
            ox = o[0] - e[0]
            oy = o[1] - e[1]
            if ox * ox + oy * oy < 36:
                o[5] = 1


def shoot():
    global kills, ammo
    if ammo <= 0:
        return False
    ammo -= 1
    c = cos(pa)
    s = sin(pa)
    for o in enemies:                        # gunfire wakes enemies within 8 cells
        if o[2] > 0 and o[5] == 0:
            ox = o[0] - px
            oy = o[1] - py
            if ox * ox + oy * oy < 64:
                o[5] = 1
    best = None
    bt = 99.0
    for e in enemies:
        if e[2] <= 0:
            continue
        rx = e[0] - px
        ry = e[1] - py
        ty = c * rx + s * ry
        if ty < 0.3 or ty > bt:
            continue
        if abs(c * ry - s * rx) < (0.4 if e[7] == 2 else 0.3) and los(px, py, e[0], e[1]):
            best = e
            bt = ty
    if best:
        best[2] -= 1
        best[3] = 0.15
        if best[2] <= 0:
            kills += 1
        else:
            wake(best)
            if rnd() < ET[best[7]][5]:       # flinch: cancels an attack in progress
                best[5] = 3
                best[6] = 0.35
    return True


def move(dx, dy):
    global px, py, hp, ammo
    nx = px + dx
    if not solid(nx + (0.25 if dx > 0 else -0.25), py):
        px = nx
    ny = py + dy
    if not solid(px, ny + (0.25 if dy > 0 else -0.25)):
        py = ny
    for it in items:
        if it[3] and abs(it[0] - px) < 0.6 and abs(it[1] - py) < 0.6:
            it[3] = 0
            if it[2] == 1:
                ammo += 12
            else:
                hp = min(100, hp + 25)


def flow():
    # breadth-first distance from the player's cell, so enemies can path around walls
    global DIST, dcell
    c = int(py) * MW + int(px)
    if c == dcell:
        return
    dcell = c
    D = [999] * 256
    D[c] = 0
    q = [c]
    i = 0
    while i < len(q):
        a = q[i]
        i += 1
        da = D[a] + 1
        for b in (a - 1, a + 1, a - MW, a + MW):
            if D[b] > da and MS[b] == ".":
                D[b] = da
                q.append(b)
    DIST = D


def mv(e, ux, uy, m):
    nx = e[0] + ux * m
    ny = e[1] + uy * m
    if not solid(nx + (0.2 if ux > 0 else -0.2), e[1]):
        e[0] = nx
    if not solid(e[0], ny + (0.2 if uy > 0 else -0.2)):
        e[1] = ny


def idle_move(e, dt):
    if e[6] <= 0:                            # pick a new wander direction
        a = int(rnd() * 4)
        e[9] = (1, -1, 0, 0)[a]
        e[10] = (0, 0, 1, -1)[a]
        e[6] = 1.0 + rnd() * 2.0
        if rnd() < 0.4:
            e[9] = e[10] = 0
    mv(e, e[9], e[10], ESPD * 0.4 * dt)


def chase(e, dx, dy, d, dt):
    et = ET[e[7]]
    spd = ESPD * et[0]
    if e[11]:                                # can see the player
        if et[2]:                            # ranged: hold 2.5-5.5 cells, strafe
            if d < 2.5:
                mv(e, -dx / d, -dy / d, spd * dt)
            elif d > 5.5:
                mv(e, dx / d, dy / d, spd * dt)
            else:
                if e[6] <= 0:
                    e[8] = -e[8]
                    e[6] = 1.0 + rnd() * 1.5
                mv(e, -dy / d * e[8], dx / d * e[8], spd * 0.7 * dt)
            if e[4] <= 0 and d < 7:
                e[5] = 2
                e[6] = et[3]
                e[9] = px
                e[10] = py
        else:                                # melee: rush, then wind up a swing
            if d > 1.0:
                mv(e, dx / d, dy / d, spd * dt)
            if d < 1.6 and e[4] <= 0:
                e[5] = 2
                e[6] = et[3]
    else:                                    # no line of sight: follow the path
        c = int(e[1]) * MW + int(e[0])
        best = c
        bd = DIST[c]
        for b in (c - 1, c + 1, c - MW, c + MW):
            if DIST[b] < bd:
                bd = DIST[b]
                best = b
        if best != c:
            ux = best % MW + 0.5 - e[0]
            uy = best // MW + 0.5 - e[1]
            dd = sqrt(ux * ux + uy * uy) + 0.001
            mv(e, ux / dd, uy / dd, spd * dt)
        else:
            mv(e, dx / d, dy / d, spd * dt)


def fire(e, d):
    global hp, dmg
    et = ET[e[7]]
    e[5] = 1
    e[6] = 0.3
    e[4] = et[4] + rnd() * 0.8
    if et[2]:
        if not e[11]:
            return
        ch = 0.9 - d * 0.09                  # farther = less accurate
        if abs(px - e[9]) + abs(py - e[10]) > 0.6:
            ch -= 0.3                        # you dodged while it aimed
        if ch < 0.15:
            ch = 0.15
        hit = rnd() < ch
    else:
        hit = d < 1.7
    if hit:
        hp -= et[6]
        dmg = 0.25


def think(dt):
    global dmg, flash
    if dmg > 0:
        dmg -= dt
    if flash > 0:
        flash -= dt
    flow()
    for e in enemies:
        if e[2] <= 0:
            continue
        if e[3] > 0:
            e[3] -= dt
        if e[4] > 0:
            e[4] -= dt
        e[6] -= dt
        dx = px - e[0]
        dy = py - e[1]
        d = sqrt(dx * dx + dy * dy) + 0.001
        e[12] -= dt
        if e[12] <= 0:                       # sight check every 0.12 s
            e[11] = d < 11 and los(e[0], e[1], px, py)
            e[12] = 0.12
        st = e[5]
        if st == 0:
            if e[11] and d < 9:
                wake(e)
            else:
                idle_move(e, dt)
        elif st == 3:
            if e[6] <= 0:
                e[5] = 1
                e[6] = 0.3
        elif st == 2:
            if e[6] <= 0:
                fire(e, d)
        else:
            chase(e, dx, dy, d, dt)
        for o in enemies:                    # don't stack on top of each other
            if o is not e and o[2] > 0:
                ox = e[0] - o[0]
                oy = e[1] - o[1]
                if ox < 0.7 and ox > -0.7 and oy < 0.7 and oy > -0.7:
                    dd = sqrt(ox * ox + oy * oy) + 0.001
                    mv(e, ox / dd, oy / dd, 0.6 * dt)


def act(a):
    global pa, flash
    if a == "L":
        pa -= TURN
    elif a == "R":
        pa += TURN
    elif a == "U":
        move(cos(pa) * STEP, sin(pa) * STEP)
    elif a == "D":
        move(-cos(pa) * STEP, -sin(pa) * STEP)
    elif a == "F":
        if shoot():
            flash = 0.12


# ----------------------------------------------------------------- screens
def panel(x, y, w, h):
    set_color(0, 0, 0)
    frect(x, y, w, h)
    set_color(200, 30, 30)
    frect(x, y, w, 2)
    frect(x, y + h - 2, w, 2)
    frect(x, y, 2, h)
    frect(x + w - 2, y, 2, h)


def ctext(yb, s):
    draw_text(SW // 2 - 4 * len(s), yb, s)


def wait_any():
    while rawk() is not None:
        pass
    while True:
        k = rawk()
        if k is not None:
            return k


def title():
    set_color(10, 0, 0)
    frect(0, 0, SW, SH)
    for i in range(10):
        set_color(50 + i * 20, i * 10, 0)
        frect(0, SH - (10 - i) * 5, SW, 5)
    set_color(150, 0, 0)
    frect(0, 36, SW, 70)
    set_color(255, 80, 20)
    frect(0, 36, SW, 3)
    frect(0, 103, SW, 3)
    set_color(255, 255, 255)
    ctext(74, "M I N I - D O O M")
    set_color(255, 200, 40)
    ctext(96, "TI-84 EVO EDITION")
    panel(SW // 2 - 90, 122, 180, 40)
    set_color(255, 255, 255)
    ctext(147, "PRESS ANY KEY")
    set_color(170, 170, 170)
    ctext(SH - 14, "YOU SET THE CONTROLS NEXT")
    wait_any()


def calibrate():
    done = ""
    for n in ["LEFT", "RIGHT", "UP", "DOWN", "FIRE", "QUIT"]:
        set_color(10, 0, 0)
        frect(0, 0, SW, SH)
        panel(20, 30, SW - 40, SH - 60)
        set_color(255, 255, 255)
        ctext(62, "SET YOUR CONTROLS")
        set_color(255, 200, 40)
        ctext(100, "PRESS KEY FOR: " + n)
        set_color(170, 170, 170)
        ctext(134, "ARROWS, ENTER, CLEAR WORK")
        ctext(162, done)
        k = wait_any()
        bind[n] = k
        done += n[0] + "=" + str(k) + " "


def ending(win):
    panel(SW // 2 - 100, SH // 2 - 45, 200, 90)
    if win:
        set_color(80, 255, 80)
        ctext(SH // 2 - 8, "LEVEL CLEAR!")
        set_color(255, 255, 255)
        ctext(SH // 2 + 20, "ALL DEMONS DESTROYED")
    else:
        set_color(255, 60, 60)
        ctext(SH // 2 - 8, "YOU DIED")
        set_color(255, 255, 255)
        ctext(SH // 2 + 20, "KILLS: " + str(kills) + " / " + str(len(enemies)))
    wait_any()


def now():
    try:
        return clock()
    except Exception:
        return None


def main():
    global hp
    title()
    calibrate()
    reset()
    invalidate()
    keymap = {}
    for a, n in (("L", "LEFT"), ("R", "RIGHT"), ("U", "UP"), ("D", "DOWN"), ("F", "FIRE")):
        keymap[bind[n]] = a
    last = now()
    pend = None
    render()
    while True:
        k = rawk()
        if k is None:
            k = pend
        pend = None
        if k is not None and k == bind["QUIT"]:
            break
        if k in keymap:
            act(keymap[k])
        t = now()
        if t is None or last is None:
            dt = 0.1
        else:
            dt = t - last
            if dt > 0.3:
                dt = 0.3
        last = t
        think(dt)
        render()
        pend = rawk()                    # catch a key pressed while drawing
        if hp <= 0:
            hp = 0
            render()
            ending(False)
            break
        if kills >= len(enemies):
            ending(True)
            break


main()
