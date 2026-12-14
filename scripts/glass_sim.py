#!/usr/bin/env python3
"""Physically-based offline render of the recording pill as a glass slab.

Model (viewer looks straight down at a self-luminous screen):
  * height field h(x, y): flat slab of thickness T with a quarter-ellipse
    fillet of width W_FILLET along the capsule outline;
  * per pixel, surface slope alpha = atan(|grad h|); Snell refraction inside
    the glass bends the sight line toward the interior by
    delta = alpha - asin(sin(alpha) / N); the screen pixel seen is displaced
    inward by h * tan(delta);
  * radiance is conserved through refraction (no darkening, no blur);
  * Fresnel reflectance R(alpha) mixes in a reflection of the environment,
    modelled as bright above the screen and dark below (specular rim).

Usage: glass_sim.py [out_dir] [--n 1.5] [--thick 8] [--fillet 14]
Writes glass_sim.png (background | through glass) and glass_sim_zoom.png.
Also exports the displacement map / rim overlay the app uses (see --export).
"""
import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from scrivo.glass import (  # noqa: E402
    W_PT, H_PT, glass_maps, render, bilinear,
    REFRACTIVE_INDEX, SLAB_THICKNESS_PT, FILLET_WIDTH_PT, FILLET_EXPONENT,
)

# ---- AppKit helpers (no PIL in this project) -------------------------------

def make_background(width, height, scale):
    from AppKit import (NSBitmapImageRep, NSGraphicsContext, NSColor, NSFont,
                        NSBezierPath, NSMakeRect, NSGradient, NSString,
                        NSFontAttributeName, NSForegroundColorAttributeName)
    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, width, height, 8, 4, True, False, "NSDeviceRGBColorSpace", 0, 0)
    ctx = NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    NSGraphicsContext.saveGraphicsState(); NSGraphicsContext.setCurrentContext_(ctx)
    NSColor.whiteColor().set(); NSBezierPath.fillRect_(NSMakeRect(0, 0, width, height))
    # dark block on the right, gradient block on the left
    NSColor.colorWithCalibratedWhite_alpha_(0.15, 1).set()
    NSBezierPath.fillRect_(NSMakeRect(width * 0.72, 0, width * 0.28, height))
    grad = NSGradient.alloc().initWithStartingColor_endingColor_(
        NSColor.colorWithCalibratedRed_green_blue_alpha_(0.2, 0.5, 1.0, 1),
        NSColor.colorWithCalibratedRed_green_blue_alpha_(1.0, 0.6, 0.2, 1))
    grad.drawInRect_angle_(NSMakeRect(0, 0, width * 0.22, height), 90)
    attrs = {NSFontAttributeName: NSFont.systemFontOfSize_(11 * scale),
             NSForegroundColorAttributeName: NSColor.blackColor()}
    small = {NSFontAttributeName: NSFont.systemFontOfSize_(7 * scale),
             NSForegroundColorAttributeName: NSColor.colorWithCalibratedWhite_alpha_(0.35, 1)}
    y = height - 16 * scale
    while y > 0:
        NSString.stringWithString_("The quick brown fox jumps over 1234567890 lazy dogs  가나다라마바사").drawAtPoint_withAttributes_((6 * scale, y), attrs)
        NSString.stringWithString_("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor").drawAtPoint_withAttributes_((6 * scale, y - 9 * scale), small)
        y -= 20 * scale
    NSGraphicsContext.restoreGraphicsState()
    buf = rep.bitmapData()
    arr = np.frombuffer(buf, dtype=np.uint8, count=height * rep.bytesPerRow()).reshape(height, rep.bytesPerRow() // 4, 4)[:, :width, :3]
    return arr.astype(float) / 255.0


def save_png(path, rgb, alpha=None):
    from AppKit import NSBitmapImageRep, NSPNGFileType
    h, w = rgb.shape[:2]
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    rgba[..., :3] = np.clip(rgb * 255 + 0.5, 0, 255).astype(np.uint8)
    rgba[..., 3] = 255 if alpha is None else np.clip(alpha * 255 + 0.5, 0, 255).astype(np.uint8)
    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, w, h, 8, 4, True, False, "NSDeviceRGBColorSpace", w * 4, 32)
    buf = rep.bitmapData()
    buf[:h * w * 4] = rgba.tobytes()
    data = rep.representationUsingType_properties_(NSPNGFileType, None)
    data.writeToFile_atomically_(path, True)


def upscale(img, k):
    return np.repeat(np.repeat(img, k, axis=0), k, axis=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir", nargs="?", default=".")
    ap.add_argument("--n", type=float, default=REFRACTIVE_INDEX)
    ap.add_argument("--thick", type=float, default=SLAB_THICKNESS_PT, help="slab thickness, pt")
    ap.add_argument("--fillet", type=float, default=FILLET_WIDTH_PT, help="fillet width, pt")
    ap.add_argument("--exp", type=float, default=FILLET_EXPONENT, help="edge profile exponent")
    ap.add_argument("--scale", type=float, default=2.0)
    args = ap.parse_args()
    s = args.scale
    pad_x, pad_y = int(30 * s), int(24 * s)
    pw, ph = int(W_PT * s), int(H_PT * s)
    bg = make_background(pw + 2 * pad_x, ph + 2 * pad_y, s)
    out = render(bg, pad_x, pad_y, s, args.n, args.thick, args.fillet, args.exp)
    side = np.concatenate([bg, np.ones((bg.shape[0], 4, 3)), out], axis=1)
    os.makedirs(args.out_dir, exist_ok=True)
    save_png(os.path.join(args.out_dir, "glass_sim.png"), side)
    crop = out[pad_y - 6 * int(s):pad_y + ph + 6 * int(s), pad_x - 6 * int(s):pad_x + int(90 * s)]
    save_png(os.path.join(args.out_dir, "glass_sim_zoom.png"), upscale(crop, 3))
    print("wrote", os.path.join(args.out_dir, "glass_sim.png"))


if __name__ == "__main__":
    main()
