#!/usr/bin/env python3
"""Draws Plugway's icon and Sock's six faces from the numbers below.

    .venv/bin/python brand/make-brand.py

Needs Playwright with Google Chrome (PNGs are the SVGs, rendered). Everything lands next to this file.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATES = ("on", "waking", "asleep", "off", "down", "disconnected")
BOX = 96


@dataclass(frozen=True)
class Face:
    """Sock in a 96 x 96 box. Points are centres, r is a radius, w a stroke width."""
    plate: float = 88          # side; centred in the box
    corner: float = 21         # 24% of the side
    rim: float = 2             # darker edge at the top and sides...
    rim_bottom: float = 5      # ...and below, so the plate has thickness
    eye_x: float = 19.5        # distance from the middle line
    eye_y: float = 43
    eye_r: float = 8.5
    mouth_y: float = 65
    mouth_r: float = 11.5
    shade: float = 3           # height of the darker inner edge at the top of a hole
    yawn: tuple[float, float] = (9, 14.5)
    dot_r: float = 4.5         # sleeping mouth
    line_w: float = 5.5        # closed eyes, crosses, wavy mouth
    lid: float = 9             # half the length of a closed eye
    cross: float = 5.5         # half the side of a cross
    lamp_x: float = 76
    lamp_y: float = 20
    lamp_r: float = 6          # the lens
    bezel_r: float = 8.25      # the dark ring it sits in
    alarm_r: float = 9.5        # the red ring when it is down
    dash: tuple[float, float, int] = (4, 8.5, 16)   # empty socket: width, dash length, how many


@dataclass(frozen=True)
class Colours:
    ground: str = "#4A0D18"
    ivory: str = "#F6ECDA"
    rim: str = "#C9B08F"
    hole: str = "#2A0810"
    shade: str = "#120306"
    lamp: str = "#FFA63D"
    lens_off: str = "#6E4B48"
    trouble: str = "#FF6B5E"
    off_plate: str = "#8F7F76"
    off_rim: str = "#6B5C55"
    off_hole: str = "#55443F"
    absent: str = "#95807A"    # 3:1 on the dark, the light and the oxblood ground


F, C = Face(), Colours()

TILE_CORNER = 22               # of the rounded icon, in a 96 box
PLATE_IN_TILE = 0.78           # plate side / tile side: icon.svg
PLATE_IN_FLAT = 0.68           # full-bleed square: room for the launcher's own mask
PLATE_IN_ADAPTIVE = 0.50       # its rounded corners stay inside the 66/108 safe circle
MONO_LAMP_R = 6                # a solid cut-out: a ring would close up at 24 px
ICON_SIZES = (32, 180, 192, 512, 1024)
IOS_SIZE = 180                 # the home-screen icon: iOS paints transparent corners black


def n(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def hole(x: float, y: float, rx: float, ry: float, f: Face, c: Colours) -> str:
    """A hole with a darker crescent along its upper edge."""
    d = f.shade
    a, low = rx * math.sqrt(1 - (d / 2 / ry) ** 2), y + d / 2
    crescent = (f"M{n(x - a)} {n(low)}A{n(rx)} {n(ry)} 0 1 1 {n(x + a)} {n(low)}"
                f"A{n(rx)} {n(ry)} 0 0 0 {n(x - a)} {n(low)}Z")
    return ellipse(x, y, rx, ry, c.hole) + f'<path fill="{c.shade}" d="{crescent}"/>'


def ellipse(x: float, y: float, rx: float, ry: float, fill: str) -> str:
    return f'<ellipse cx="{n(x)}" cy="{n(y)}" rx="{n(rx)}" ry="{n(ry)}" fill="{fill}"/>'


def stroke(d: str, width: float, colour: str) -> str:
    return (f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{n(width)}" '
            'stroke-linecap="round" stroke-linejoin="round"/>')


def part(name: str, body: str) -> str:
    return f'<g class="{name}">{body}</g>'


def rect(x: float, y: float, w: float, h: float, r: float, attrs: str) -> str:
    return f'<rect x="{n(x)}" y="{n(y)}" width="{n(w)}" height="{n(h)}" rx="{n(r)}" {attrs}/>'


def plate(f: Face, body: str, rim: str) -> str:
    edge = (BOX - f.plate) / 2
    inner = f.plate - 2 * f.rim
    return part("plate", rect(edge, edge, f.plate, f.plate, f.corner, f'fill="{rim}"')
                + rect(edge + f.rim, edge + f.rim, inner, f.plate - f.rim - f.rim_bottom,
                       f.corner - f.rim, f'fill="{body}"'))


def lamp(state: str, f: Face, c: Colours) -> str:
    def disc(r: float, fill: str) -> str:
        return ellipse(f.lamp_x, f.lamp_y, r, r, fill)

    if state == "down":
        return part("lamp", disc(f.alarm_r, c.trouble) + disc(f.alarm_r - 4, c.hole))
    lens = c.lamp if state in ("on", "waking") else c.lens_off
    return part("lamp", disc(f.bezel_r, c.hole) + disc(f.lamp_r, lens))


def closed_eye(x: float, f: Face, c: Colours) -> str:
    half = f.lid - f.line_w / 2
    return stroke(f"M{n(x - half)} {n(f.eye_y)}H{n(x + half)}", f.line_w, c.hole)


def crossed_eye(x: float, f: Face, c: Colours) -> str:
    k, y = f.cross, f.eye_y
    return stroke(f"M{n(x - k)} {n(y - k)}L{n(x + k)} {n(y + k)}M{n(x + k)} {n(y - k)}L{n(x - k)} {n(y + k)}",
                  f.line_w, c.hole)


def wavy_mouth(f: Face, c: Colours) -> str:
    x, y = BOX / 2, f.mouth_y
    return stroke(f"M{n(x - 16.5)} {n(y)}q5.5 -10 11 0t11 0t11 0", f.line_w, c.hole)


def sock(state: str, f: Face = F, c: Colours = C) -> str:
    """The parts of one face, without the <svg> around them."""
    mid, left, right = BOX / 2, BOX / 2 - f.eye_x, BOX / 2 + f.eye_x

    def eye(x: float) -> str:
        return hole(x, f.eye_y, f.eye_r, f.eye_r, f, c)

    if state == "disconnected":
        w, dash, count = f.dash
        side, radius = f.plate - w, f.corner - w / 2
        edge, straight = (BOX - side) / 2, side - 2 * radius
        step = (4 * straight + 2 * math.pi * radius) / count
        offset = (dash - straight) / 2     # a dash sits in the middle of every side
        return part("plate", rect(edge, edge, side, side, radius,
                                  f'fill="none" stroke="{c.absent}" stroke-width="{n(w)}" '
                                  f'stroke-dasharray="{n(dash)} {step - dash:.3f}" stroke-dashoffset="{n(offset)}" stroke-linecap="round"'))
    if state == "off":
        flat = c.off_hole
        return (plate(f, c.off_plate, c.off_rim)
                + part("eye-l", ellipse(left, f.eye_y, f.eye_r, f.eye_r, flat))
                + part("eye-r", ellipse(right, f.eye_y, f.eye_r, f.eye_r, flat))
                + part("mouth", ellipse(mid, f.mouth_y, f.mouth_r, f.mouth_r, flat))
                + part("lamp", ellipse(f.lamp_x, f.lamp_y, f.lamp_r, f.lamp_r, flat)))
    eyes = {
        "on": (eye(left), eye(right)),
        "waking": (eye(left), closed_eye(right, f, c)),
        "asleep": (closed_eye(left, f, c), closed_eye(right, f, c)),
        "down": (crossed_eye(left, f, c), crossed_eye(right, f, c)),
    }[state]
    mouth = {
        "on": lambda: hole(mid, f.mouth_y, f.mouth_r, f.mouth_r, f, c),
        "waking": lambda: hole(mid, f.mouth_y, *f.yawn, f, c),
        "asleep": lambda: ellipse(mid, f.mouth_y, f.dot_r, f.dot_r, c.hole),
        "down": lambda: wavy_mouth(f, c),
    }[state]()
    return (plate(f, c.ivory, c.rim) + part("eye-l", eyes[0]) + part("eye-r", eyes[1])
            + part("mouth", mouth) + lamp(state, f, c))


def svg(body: str, title: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {BOX} {BOX}" role="img">'
            f"<title>{title}</title>{body}</svg>\n")


def placed(body: str, share: float, f: Face = F) -> str:
    """Sock centred in a tile, the plate taking `share` of its side."""
    k = share * BOX / f.plate
    shift = BOX / 2 * (1 - k)
    return f'<g transform="translate({n(shift)} {n(shift)}) scale({k:.4f})">{body}</g>'


def tile(corner: float, share: float, f: Face = F, c: Colours = C) -> str:
    return rect(0, 0, BOX, BOX, corner, f'fill="{c.ground}"') + placed(sock("on", f, c), share, f)


def mono(f: Face = F) -> str:
    """One colour: the holes and the lamp are cut out of the plate."""
    def circle(x: float, y: float, r: float) -> str:
        return f"M{n(x - r)} {n(y)}a{n(r)} {n(r)} 0 1 0 {n(2 * r)} 0a{n(r)} {n(r)} 0 1 0 {n(-2 * r)} 0Z"

    e, r, flat = (BOX - f.plate) / 2, f.corner, f.plate - 2 * f.corner
    outline = (f"M{n(e + r)} {n(e)}h{n(flat)}a{n(r)} {n(r)} 0 0 1 {n(r)} {n(r)}v{n(flat)}"
               f"a{n(r)} {n(r)} 0 0 1 {n(-r)} {n(r)}h{n(-flat)}a{n(r)} {n(r)} 0 0 1 {n(-r)} {n(-r)}"
               f"v{n(-flat)}a{n(r)} {n(r)} 0 0 1 {n(r)} {n(-r)}Z")
    holes = [(BOX / 2 - f.eye_x, f.eye_y, f.eye_r), (BOX / 2 + f.eye_x, f.eye_y, f.eye_r),
             (BOX / 2, f.mouth_y, f.mouth_r), (f.lamp_x, f.lamp_y, MONO_LAMP_R)]
    return (f'<path fill="currentColor" fill-rule="evenodd" d="{outline}'
            + "".join(circle(*h) for h in holes) + '"/>')


def sheet() -> str:
    """Everything on the three grounds, at real sizes."""
    grounds = (("Oxblood", C.ground, C.ivory), ("App ground", "#160B0E", C.ivory), ("Light ground", "#FBF5EA", C.hole))
    names = ("icon", "icon-mono") + tuple(f"sock-{s}" for s in STATES)
    blocks = []
    for title, ground, ink in grounds:
        rows = []
        for name in names:
            art = (HERE / f"{name}.svg").read_text()
            cells = "".join(f'<td><div style="width:{s}px;height:{s}px">{art}</div></td>' for s in (16, 24, 32, 48, 96))
            rows.append(f"<tr><th>{name}</th>{cells}</tr>")
        blocks.append(f'<section style="background:{ground};color:{ink}"><h2>{title}</h2><table>'
                      "<tr><th></th><th>16</th><th>24</th><th>32</th><th>48</th><th>96</th></tr>"
                      + "".join(rows) + "</table></section>")
    return ("<!doctype html><style>body{margin:0;display:flex;width:1380px;font:13px system-ui}section{flex:1;padding:20px 24px 28px}"
            "h2{font-size:16px;margin:0 0 8px}th{font-weight:400;text-align:left;padding-right:12px}"
            "td{padding:7px 12px 7px 0;vertical-align:middle}svg{display:block;width:100%;height:100%}</style>"
            + "".join(blocks))


def main() -> None:
    from playwright.sync_api import sync_playwright

    files = {
        "icon": svg(tile(TILE_CORNER, PLATE_IN_TILE), "Plugway"),
        "icon-flat": svg(tile(0, PLATE_IN_FLAT), "Plugway"),
        "icon-foreground": svg(placed(sock("on"), PLATE_IN_ADAPTIVE), "Plugway"),
        "icon-mono": svg(mono(), "Plugway"),
        **{f"sock-{s}": svg(sock(s), f"Sock, {s}") for s in STATES},
    }
    for name, text in files.items():
        (HERE / f"{name}.svg").write_text(text)

    pngs = [("icon-flat" if s == IOS_SIZE else "icon", s, f"icon-{s}.png") for s in ICON_SIZES]
    pngs += [("icon-flat", 1024, "icon-flat-1024.png"), ("icon-foreground", 432, "icon-foreground-432.png")]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page()
        for source, size, target in pngs:
            page.set_viewport_size({"width": size, "height": size})
            page.set_content("<!doctype html><style>body{margin:0}svg{display:block;width:100vw;height:100vh}</style>" + files[source])
            page.screenshot(path=HERE / target, omit_background=True)
        page.set_viewport_size({"width": 1380, "height": 100})
        page.set_content(sheet())
        page.screenshot(path=HERE / "sheet.png", full_page=True)
        browser.close()
    print(f"{len(files)} SVGs, {len(pngs) + 1} PNGs in brand/")


if __name__ == "__main__":
    main()
