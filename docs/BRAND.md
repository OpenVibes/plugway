# Plugway: how it looks

**Slogan:** Every tool, one plug.

**The idea.** The object behind the whole product is an **extension board**: one ivory strip, one cable to the wall, and a row of
sockets that each have their own rocker switch and a small lamp. An app is a plug in a socket. That is exactly what Plugway does:
many plugs, one cable to the agent, and a switch for each.

**The character: Sock.** A round-pin socket turned upside down is a face: two small holes are the eyes, the big one is an
open mouth. Sock is the logo, and Sock shows what state an app is in. Learn the face once and you can read every screen:

| State | Face | Lamp |
|---|---|---|
| on | eyes round and open, mouth a round "o" | lit, amber |
| waking | one eye open, one still a line; the mouth yawns (taller) | blinking slowly |
| asleep | both eyes are short horizontal lines, mouth a small dot | off |
| off | plate goes dim, eyes and mouth are flat holes with no life in them | off |
| down | eyes are two small crosses, mouth a wavy line | off, red ring |
| disconnected | dashed outline of the plate, no face | none |

Always write the state in words next to the face; never rely on colour or the face alone. Blinking: when on, Sock blinks every 4 to 9 seconds
(random per socket, about 140 ms). No other idle animation. With reduced motion there is no blink.

## Colours

| Name | Value | Use |
|---|---|---|
| Oxblood | `#4A0D18` | the ground of the landing page and the icon |
| Deep oxblood | `#2A0810` | the darker end of the story, shadows |
| App ground | `#160B0E` | the web and phone app's background (dark, warm, nearly neutral) |
| Panel | `#211316` | flat panels |
| Line | `#3A2529` | hairlines |
| Ivory | `#F6ECDA` | the board, main text on dark, primary buttons (oxblood text on ivory) |
| Dim ivory | `#B9A79C` | second text (4.5:1 on App ground) |
| Lamp | `#FFA63D` | the one accent, and it means one thing: **power is on**. Never decoration |
| Copper | `#C98255` | cables and wires only |
| Okay | `#8FD6A0` | allowed, accepted, saved |
| Trouble | `#FF6B5E` | down, failed, refused, destructive buttons |
| Asleep | `#8C9BC9` | the asleep state's text and moon |

Light theme for the phone and web app: ground `#FBF5EA`, panel `#FFFFFF`, line `#E7DAC6`, text `#2A0810`, second text `#75605A`,
primary buttons oxblood with ivory text; lamp `#D97706` for text-sized uses. Both follow the system, with a switch.

No gradients as decoration, no glows, no glass. The lamp may have a small soft halo in the 3D scene only.

## Type

**Archivo** (variable, width 62 to 125, weight 100 to 900, OFL), self-hosted as one woff2 with its licence. Headlines: width 118 to 125, weight 750 to
850, tight leading, sentence case. Text: width 100, weight 400 to 500. Numbers in tables are tabular. Monospace (the system's) only for code,
tool names and arguments.

## Shape

The ivory plate: a rounded square, corner about 24% of its side. Rocker switches are the app's toggle everywhere (web and phone): a
physical two-part rocker that tips, with the lamp dot in it, not a sliding pill. Panels have 10 px corners, buttons sit on a 2 px edge and press in.

## The icon

An ivory plate with Sock's face (three dark holes) on an oxblood tile, and one lit amber lamp dot in the plate's top right corner. It must
read at 24 px and in one colour. Everything is made by `brand/make-brand.py` from numbers in one place: `icon.svg`, `icon-flat.svg`
(full-bleed square for Android and iOS), `icon-foreground.svg` (adaptive icon), `icon-mono.svg`, PNGs in 32, 180, 192, 512, 1024, and
`sock-<state>.svg` for the six states.

## Voice

Plain, short, a little dry. "Texloft is asleep. It wakes when an agent calls it." "Nothing needs you." Numbers over adjectives. Never "seamless",
"powerful", "supercharge". Plugway is described on its own terms and never compared with another product.
