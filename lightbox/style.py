"""Taste lives here. Every default is meant to look right with nothing set; change a value once, every film follows.

World unit is the millimetre: film, mounts and prints keep their real sizes, so proportions come out right by themselves.
"""
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
FONTS = ASSETS / 'fonts'


@dataclass(frozen=True)
class Surface:
    base: tuple          # what lies under the photographs
    ink: tuple
    muted: tuple
    room: tuple          # beyond the table's edge
    lamp: bool           # lit from behind: bezel, bloom, lamp switch


# The lamp colours were measured on a filmed light box; the three papers are Platen's mats.
SURFACES = {
    'lightbox': Surface((214, 226, 218), (24, 27, 26), (92, 104, 98), (30, 32, 34), True),
    'daylight': Surface((236, 239, 238), (22, 23, 24), (100, 104, 106), (28, 29, 31), True),
    'paper': Surface((0xF8, 0xF6, 0xF1), (0x1D, 0x1C, 0x19), (0x6E, 0x69, 0x60), (0xF8, 0xF6, 0xF1), False),
    'rag': Surface((0xFA, 0xF8, 0xF4), (0x21, 0x1F, 0x1B), (0x76, 0x70, 0x66), (0xFA, 0xF8, 0xF4), False),
    'white': Surface((255, 255, 255), (0x1C, 0x1C, 0x1C), (0x70, 0x70, 0x70), (255, 255, 255), False),
    'darkroom': Surface((0x15, 0x15, 0x14), (0xEC, 0xE7, 0xDD), (0x9A, 0x94, 0x88), (0x15, 0x15, 0x14), False),
}

REBATE = (17, 15, 14)            # unexposed reversal film: dense, never pure black over a lamp
EDGE_PRINT = (233, 160, 62)      # edge lettering on reversal film
MASK = (247, 160, 108)           # colour-negative base relative to the lamp: negative.BASE as sRGB
MASK_PRINT = (92, 56, 60)       # edge lettering on a negative
CHINAGRAPH = (206, 38, 30)       # the editor's wax pencil
CARD = (0xFA, 0xF8, 0xF4)
MOUNT_RIM, MOUNT_PRINT = (58, 54, 52), (24, 22, 22)       # the side of a slide mount, and what the lab stamps on its face

ASPECTS = {'16:9': (16, 9), '9:16': (9, 16), '1:1': (1, 1), '4:5': (4, 5), '3:4': (3, 4), '4:3': (4, 3), '21:9': (21, 9)}

UNLIT = (.34, .365, .40)         # the table with its lamp off, by whatever light is in the room
BPM = 84
BLOOM, GRAIN = 0.16, 1.3         # bloom fades out as a photograph fills the screen, so its own tones stay true
IRIS = 0.055                     # lens opening as a share of picture width: how fast a leaning view falls out of focus
SHUTTER = 0.5                    # 180 degree shutter
NOISE_SCALE = 16                 # grain is stored as 128 + 16 * value, so a byte resolves a sixteenth of a level


def noise(h, w, short, grain=GRAIN):
    """Luminance grain, a little clumped, plus half a level of dither. Seeded: every process gets the same."""
    r = np.random.default_rng(3)
    g = cv2.GaussianBlur(r.standard_normal((h, w)).astype(np.float32), (0, 0), .7 * max(1, short / 1080), borderType=cv2.BORDER_REFLECT)
    g = g * grain / g.std() + r.uniform(-.5, .5, g.shape)
    return np.clip(np.rint(128 + NOISE_SCALE * g), 0, 255).astype(np.uint8)
