# MINI-DOOM for TI-84 Evo (Python) - every pixel drawn with ti_draw
# On first run you press a key for LEFT/RIGHT/UP/DOWN/FIRE/QUIT
from ti_draw import *
from ti_system import *
from math import sin, cos, pi, sqrt, atan2

W, VH, HH = 320, 192, 48      # screen width, 3D view height, HUD height
COLS = 64
CW = W // COLS
FOV = 1.05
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

# --- safe wrappers: some calculators reject buffering, shapes or off-screen sizes ---
SH = 240


def setup():
    try:
        use_buffer()
    except Exception:
        pass


def flip():
    try:
        paint_buffer()
    except Exception:
        pass


def frect(x, y, w, h):
    # clip to the screen and skip empty rects, so ti_draw never sees a negative size
    x = int(x)
    y = int(y)
    w = int(w)
    h = int(h)
    if x < 0:
        w += x
        x = 0
    if y < 0:
        h += y
        y = 0
    if x + w > W:
        w = W - x
    if y + h > SH:
        h = SH - y
    if w > 0 and h > 0:
        try:
            fill_rect(x, y, w, h)
        except Exception:
            pass


def fcirc(x, y, r):
    try:
        fill_circle(int(x), int(y), int(r))
    except Exception:
        frect(x - r, y - r, 2 * r, 2 * r)


def dcirc(x, y, r):
    try:
        draw_circle(int(x), int(y), int(r))
    except Exception:
        drect(x - r, y - r, 2 * r, 2 * r)


def drect(x, y, w, h):
    frect(x, y, w, 1)
    frect(x, y + h - 1, w, 1)
    frect(x, y, 1, h)
    frect(x + w - 1, y, 1, h)


px = py = pa = 0.0
hp = ammo = kills = dmg = flash = tick = 0
enemies = []
items = []
zb = [99.0] * COLS


def reset():
    global px, py, pa, hp, ammo, kills, dmg, flash, tick, enemies, items
    px, py, pa = 2.5, 2.5, 0.0
    hp, ammo, kills, dmg, flash, tick = 100, 40, 0, 0, 0, 0
    # x, y, hp, hurt-timer, attack-cooldown
    enemies = [[12.5, 3.5, 3, 0, 20], [13.5, 10.5, 3, 0, 40],
               [8.5, 13.5, 3, 0, 10], [5.5, 9.5, 3, 0, 30],
               [11.5, 7.5, 3, 0, 15]]
    # x, y, kind (1 = ammo, 2 = medkit), alive
    items = [[7.5, 2.5, 1, 1], [14.0, 13.5, 2, 1], [3.5, 13.5, 1, 1],
             [9.5, 6.5, 2, 1], [13.5, 6.0, 1, 1]]


def rawk():
    # non-blocking read: get_key(0) first, plain get_key() as a fallback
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


def solid(x, y):
    return MAP[int(y)][int(x)] != "."


def cast(a):
    dx, dy = cos(a), sin(a)
    ix, iy = int(px), int(py)
    ddx = abs(1 / dx) if dx else 1e9
    ddy = abs(1 / dy) if dy else 1e9
    if dx < 0:
        sx = -1
        sdx = (px - ix) * ddx
    else:
        sx = 1
        sdx = (ix + 1 - px) * ddx
    if dy < 0:
        sy = -1
        sdy = (py - iy) * ddy
    else:
        sy = 1
        sdy = (iy + 1 - py) * ddy
    side = 0
    for _ in range(40):
        if sdx < sdy:
            sdx += ddx
            ix += sx
            side = 0
        else:
            sdy += ddy
            iy += sy
            side = 1
        if MAP[iy][ix] != ".":
            break
    d = (sdx - ddx) if side == 0 else (sdy - ddy)
    w = (py + d * dy) if side == 0 else (px + d * dx)
    return d, side, w - int(w), ix, iy


# ---------------------------------------------------------------- 3D view
def draw_bg():
    n = VH // 16
    for i in range(8):                       # ceiling gradient
        set_color(14 + i * 4, 14 + i * 4, 28 + i * 6)
        frect(0, i * n, W, n + 1)
    for i in range(8):                       # floor gradient
        set_color(34 + i * 8, 26 + i * 6, 20 + i * 4)
        frect(0, VH // 2 + i * n, W, n + 1)


def draw_walls():
    for c in range(COLS):
        off = (c / COLS - 0.5) * FOV
        d, side, u, ix, iy = cast(pa + off)
        d = max(d * cos(off), 0.05)
        zb[c] = d
        h = min(int(VH / d), VH)
        top = (VH - h) // 2
        s = max(0.25, 1 - d / 10)
        if side:
            s *= 0.75
        if MAP[iy][ix] == "T":
            r, g, b = 70, 90, 120            # tech panel
        else:
            r, g, b = 170, 70, 50            # brick
            if u < 0.06 or 0.5 < u < 0.56:   # vertical mortar
                r, g, b = 80, 60, 55
        x = c * CW
        set_color(int(r * s), int(g * s), int(b * s))
        frect(x, top, CW, h)
        if h > 24:                           # horizontal mortar / panel seams
            set_color(int(r * s * 0.55), int(g * s * 0.55), int(b * s * 0.55))
            frect(x, top + h // 3, CW, 1)
            frect(x, top + 2 * h // 3, CW, 1)


def draw_enemy(cx, dist, e):
    sz = int(VH / dist * 0.8)
    if sz < 6:
        return
    fl = VH // 2 + int(VH / dist / 2)
    top = fl - sz
    u = sz // 8 + 1
    f = max(0.4, 1 - dist / 10)
    if e[3] > 0:
        body = (255, 255, 255)
        skin = (255, 255, 255)
    else:
        body = (int(130 * f), int(60 * f), int(35 * f))
        skin = (int(170 * f), int(90 * f), int(55 * f))
    set_color(int(60 * f), int(30 * f), int(20 * f))
    frect(cx - 2 * u, top + 5 * u, 2 * u - 1, 3 * u)      # legs
    frect(cx + 1, top + 5 * u, 2 * u - 1, 3 * u)
    set_color(body[0], body[1], body[2])
    frect(cx - 2 * u, top + 2 * u, 4 * u, 3 * u)          # torso
    set_color(skin[0], skin[1], skin[2])
    frect(cx - 3 * u, top + 2 * u, u, 3 * u)              # arms
    frect(cx + 2 * u, top + 2 * u, u, 3 * u)
    fcirc(cx, top + u, u)                               # head
    if e[3] == 0:
        e1 = max(1, u // 3)
        set_color(255, 230, 40)
        frect(cx - u // 2 - e1, top + u - e1, e1, e1)     # eyes
        frect(cx + u // 2, top + u - e1, e1, e1)
        set_color(120, 0, 0)
        frect(cx - u // 2, top + u + u // 3, u, max(1, u // 3))


def draw_item(cx, dist, kind):
    sz = max(3, int(VH / dist * 0.28))
    fl = VH // 2 + int(VH / dist / 2)
    f = max(0.4, 1 - dist / 10)
    if kind == 1:
        set_color(int(220 * f), int(180 * f), 0)
        frect(cx - sz, fl - sz, sz * 2, sz)
        set_color(int(90 * f), int(70 * f), 0)
        drect(cx - sz, fl - sz, sz * 2, sz)
    else:
        set_color(int(235 * f), int(235 * f), int(235 * f))
        frect(cx - sz, fl - sz, sz * 2, sz)
        set_color(int(200 * f), 0, 0)
        frect(cx - sz // 4, fl - sz + 1, max(1, sz // 2), sz - 2)
        frect(cx - sz + 2, fl - sz // 2 - sz // 6, sz * 2 - 4, max(1, sz // 3))


def draw_sprites():
    lst = []
    for e in enemies:
        if e[2] > 0:
            lst.append((e[0], e[1], 0, e))
    for it in items:
        if it[3]:
            lst.append((it[0], it[1], it[2], it))
    order = []
    for s in lst:
        dx, dy = s[0] - px, s[1] - py
        order.append((dx * dx + dy * dy, s))
    order.sort(key=lambda t: -t[0])
    for d2, s in order:
        dist = sqrt(d2)
        a = atan2(s[1] - py, s[0] - px) - pa
        while a > pi:
            a -= 2 * pi
        while a < -pi:
            a += 2 * pi
        if abs(a) > FOV / 2 + 0.2:
            continue
        sx = int((0.5 + a / FOV) * COLS)
        if sx < 0 or sx >= COLS or zb[sx] < dist:
            continue
        dist = max(dist * cos(a), 0.3)
        cx = sx * CW + CW // 2
        if s[2] == 0:
            draw_enemy(cx, dist, s[3])
        else:
            draw_item(cx, dist, s[2])


def draw_gun():
    bx = int(cos(tick * 0.5) * 4) if bobbing else 0
    by = int(abs(sin(tick * 0.5)) * 4) if bobbing else 0
    cx = W // 2 + bx
    y = VH - 58 + by
    if flash:
        set_color(255, 200, 40)
        fcirc(cx, y - 8, 16)
        set_color(255, 255, 200)
        fcirc(cx, y - 8, 8)
    set_color(70, 70, 75)
    frect(cx - 7, y, 14, 58)                       # barrel
    set_color(110, 110, 120)
    frect(cx - 5, y + 4, 4, 54)                    # highlight
    set_color(40, 40, 45)
    frect(cx - 16, y + 30, 32, 28)                 # frame
    set_color(120, 80, 40)
    frect(cx - 10, y + 46, 20, 12)                 # grip
    set_color(0, 0, 0)
    drect(cx - 7, y, 14, 58)
    drect(cx - 16, y + 30, 32, 28)
    frect(cx - 1, y - 2, 2, 5)                     # front sight


def draw_crosshair():
    set_color(255, 255, 255)
    frect(W // 2 - 1, VH // 2 - 8, 2, 6)
    frect(W // 2 - 1, VH // 2 + 3, 2, 6)
    frect(W // 2 - 8, VH // 2 - 1, 6, 2)
    frect(W // 2 + 3, VH // 2 - 1, 6, 2)


def draw_damage():
    if dmg > 0:
        t = dmg
        set_color(210, 0, 0)
        frect(0, 0, W, t)
        frect(0, VH - t, W, t)
        frect(0, 0, t, VH)
        frect(W - t, 0, t, VH)


# -------------------------------------------------------------------- HUD
def draw_face(cx, cy):
    if dmg > 2:
        set_color(220, 120, 100)
    else:
        set_color(235, 195, 150)
    fcirc(cx, cy, 17)
    set_color(0, 0, 0)
    dcirc(cx, cy, 17)
    if hp > 0:
        frect(cx - 8, cy - 6, 4, 4)
        frect(cx + 4, cy - 6, 4, 4)
        if hp > 60:
            draw_line(cx - 6, cy + 6, cx, cy + 10)
            draw_line(cx, cy + 10, cx + 6, cy + 6)
        elif hp > 30:
            draw_line(cx - 6, cy + 8, cx + 6, cy + 8)
        else:
            draw_line(cx - 6, cy + 10, cx, cy + 6)
            draw_line(cx, cy + 6, cx + 6, cy + 10)
            set_color(180, 0, 0)
            frect(cx - 12, cy - 12, 6, 2)
    else:
        draw_line(cx - 9, cy - 7, cx - 3, cy - 1)
        draw_line(cx - 3, cy - 7, cx - 9, cy - 1)
        draw_line(cx + 3, cy - 7, cx + 9, cy - 1)
        draw_line(cx + 9, cy - 7, cx + 3, cy - 1)


def draw_minimap(ox, oy):
    set_color(0, 0, 0)
    frect(ox - 1, oy - 1, 34, 34)
    for j in range(16):
        row = MAP[j]
        for i in range(16):
            if row[i] == "#":
                set_color(150, 70, 50)
                frect(ox + i * 2, oy + j * 2, 2, 2)
            elif row[i] == "T":
                set_color(80, 100, 140)
                frect(ox + i * 2, oy + j * 2, 2, 2)
    set_color(220, 0, 0)
    for e in enemies:
        if e[2] > 0:
            frect(ox + int(e[0] * 2) - 1, oy + int(e[1] * 2) - 1, 2, 2)
    set_color(80, 255, 80)
    mx, my = ox + int(px * 2), oy + int(py * 2)
    draw_line(mx, my, mx + int(cos(pa) * 5), my + int(sin(pa) * 5))
    frect(mx - 1, my - 1, 3, 3)


def draw_hud():
    y = VH
    set_color(45, 45, 50)
    frect(0, y, W, HH)
    set_color(120, 120, 130)
    frect(0, y, W, 2)
    set_color(20, 20, 24)
    frect(0, y + 2, W, 1)
    # health bar
    set_color(255, 255, 255)
    draw_text(8, y + 15, "HEALTH")
    set_color(10, 10, 10)
    frect(7, y + 19, 112, 12)
    p = max(0, hp)
    if p > 60:
        set_color(40, 200, 60)
    elif p > 30:
        set_color(230, 190, 20)
    else:
        set_color(220, 30, 30)
    frect(9, y + 21, p, 8)
    set_color(255, 255, 255)
    draw_text(8, y + 44, "AMMO " + str(ammo))
    # face panel
    set_color(25, 25, 30)
    frect(131, y + 5, 38, 38)
    draw_face(150, y + 24)
    # kills
    set_color(255, 255, 255)
    draw_text(180, y + 15, "KILLS")
    set_color(255, 200, 40)
    draw_text(180, y + 33, str(kills) + " / " + str(len(enemies)))
    draw_minimap(W - 40, y + 8)


def render():
    draw_bg()
    draw_walls()
    draw_sprites()
    draw_gun()
    draw_crosshair()
    draw_damage()
    draw_hud()


# ------------------------------------------------------------------ logic
def shoot():
    global kills, ammo
    if ammo <= 0:
        return False
    ammo -= 1
    best = None
    bd = 99
    for e in enemies:
        if e[2] <= 0:
            continue
        dx, dy = e[0] - px, e[1] - py
        d = sqrt(dx * dx + dy * dy)
        a = atan2(dy, dx) - pa
        while a > pi:
            a -= 2 * pi
        while a < -pi:
            a += 2 * pi
        if abs(a) < 0.12 and d < bd and cast(pa + a)[0] > d:
            best, bd = e, d
    if best:
        best[2] -= 1
        best[3] = 3
        if best[2] <= 0:
            kills += 1
    return True


def move(dx, dy):
    global px, py, hp, ammo
    if not solid(px + dx * 2, py):
        px += dx
    if not solid(px, py + dy * 2):
        py += dy
    for it in items:
        if it[3] and abs(it[0] - px) < 0.6 and abs(it[1] - py) < 0.6:
            it[3] = 0
            if it[2] == 1:
                ammo += 15
            else:
                hp = min(100, hp + 30)


def think():
    global hp, dmg
    if dmg > 0:
        dmg -= 1
    for e in enemies:
        if e[2] <= 0:
            continue
        if e[3] > 0:
            e[3] -= 1
        if e[4] > 0:
            e[4] -= 1
        dx, dy = px - e[0], py - e[1]
        d = sqrt(dx * dx + dy * dy)
        if 1.0 < d < 8:
            nx = e[0] + dx / d * 0.05
            ny = e[1] + dy / d * 0.05
            if not solid(nx, e[1]):
                e[0] = nx
            if not solid(e[0], ny):
                e[1] = ny
        if d < 6 and e[4] == 0 and cast(atan2(-dy, -dx))[0] > d:
            hp -= 3
            dmg = 6
            e[4] = 25


# ---------------------------------------------------------------- screens
def panel(x, y, w, h):
    set_color(0, 0, 0)
    frect(x, y, w, h)
    set_color(200, 30, 30)
    drect(x, y, w, h)
    drect(x + 2, y + 2, w - 4, h - 4)


def title():
    set_color(10, 0, 0)
    frect(0, 0, W, 240)
    for i in range(12):                       # fire glow at the bottom
        set_color(60 + i * 15, i * 8, 0)
        frect(0, 240 - (12 - i) * 6, W, 6)
    set_color(150, 0, 0)
    frect(0, 50, W, 70)
    set_color(255, 80, 20)
    frect(0, 50, W, 3)
    frect(0, 117, W, 3)
    set_color(255, 255, 255)
    draw_text(122, 90, "M I N I - D O O M")
    set_color(255, 200, 40)
    draw_text(108, 112, "TI-84 EVO  EDITION")
    panel(70, 140, 180, 50)
    set_color(255, 255, 255)
    draw_text(108, 162, "PRESS ANY KEY")
    set_color(170, 170, 170)
    draw_text(76, 182, "YOU SET THE CONTROLS NEXT")
    flip()
    while rawk() is not None:
        pass
    while rawk() is None:
        pass
    return True


def ending(win):
    panel(60, 70, 200, 90)
    if win:
        set_color(80, 255, 80)
        draw_text(110, 105, "LEVEL CLEAR!")
        set_color(255, 255, 255)
        draw_text(88, 130, "ALL DEMONS DESTROYED")
    else:
        set_color(255, 60, 60)
        draw_text(126, 105, "YOU DIED")
        set_color(255, 255, 255)
        draw_text(96, 130, "KILLS: " + str(kills) + " / " + str(len(enemies)))
    flip()


# ------------------------------------------------------------ controls
bind = {}


def calibrate():
    # learn which raw key value each action uses, so any key format works
    done = ""
    for n in ["LEFT", "RIGHT", "UP", "DOWN", "FIRE", "QUIT"]:
        while rawk() is not None:
            pass
        set_color(10, 0, 0)
        frect(0, 0, W, 240)
        panel(30, 40, 260, 160)
        set_color(255, 255, 255)
        draw_text(96, 72, "SET YOUR CONTROLS")
        set_color(255, 200, 40)
        draw_text(84, 112, "PRESS KEY FOR: " + n)
        set_color(170, 170, 170)
        draw_text(46, 148, "TIP: ARROWS, ENTER, CLEAR")
        draw_text(46, 176, done)
        while True:
            k = rawk()
            if k is not None:
                break
        bind[n] = k
        done += n[0] + "=" + str(k) + "  "
    while rawk() is not None:
        pass
    return True


# ------------------------------------------------------------------- main
setup()
bobbing = False
if title() and calibrate():
    reset()
    while True:
        k = rawk()
        bobbing = False
        if k is not None and k == bind["QUIT"]:
            break
        if k == bind["LEFT"]:
            pa -= 0.12
        elif k == bind["RIGHT"]:
            pa += 0.12
        elif k == bind["UP"]:
            move(cos(pa) * 0.18, sin(pa) * 0.18)
            bobbing = True
        elif k == bind["DOWN"]:
            move(-cos(pa) * 0.18, -sin(pa) * 0.18)
            bobbing = True
        elif k == bind["FIRE"]:
            if shoot():
                flash = 2
        tick += 1
        think()
        render()
        if flash:
            flash -= 1
        flip()
        if hp <= 0:
            hp = 0
            render()
            ending(False)
            break
        if kills >= len(enemies):
            ending(True)
            break
