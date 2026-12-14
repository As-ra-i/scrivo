"""Cross-check: the window-server `displacementMap` CAFilter fed with the
physical map from scrivo.glass must reproduce the numpy reference render.

Also decides the encoding used by the app (see scrivo.glass.encode_displacement).
Usage: glass_verify.py <out_dir> [--retina]
"""
import os
import sys

import numpy as np
from Quartz import CALayer, CAShapeLayer, CGRectMake, CGPathCreateWithRoundedRect, CATransform3DMakeScale

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from ca_probe import Renderer, image_layer, cgimage_from_rgba, CAFilter  # noqa: E402
import glass_sim as g  # noqa: E402
from scrivo import glass  # noqa: E402


def main():
    out_dir = sys.argv[1]
    retina = "--retina" in sys.argv
    s = 2.0
    pad_x, pad_y = int(30 * s), int(24 * s)
    pw, ph = int(g.W_PT * s), int(g.H_PT * s)
    W, H = pw + 2 * pad_x, ph + 2 * pad_y
    bg = g.make_background(W, H, s)
    ref = g.render(bg, pad_x, pad_y, s, glass.REFRACTIVE_INDEX, glass.SLAB_THICKNESS_PT, glass.FILLET_WIDTH_PT)

    maps = glass.glass_maps(s, glass.REFRACTIVE_INDEX, glass.SLAB_THICKNESS_PT, glass.FILLET_WIDTH_PT)
    disp_rgba, amount = glass.encode_displacement(maps[0], maps[1])
    rim_rgba = glass.encode_rim(maps[2], maps[3])

    # Layer tree in pixel units (or point units with a 2x sublayer transform when --retina)
    unit = 0.5 if retina else 1.0
    root = CALayer.layer()
    root.setAnchorPoint_((0, 0)); root.setPosition_((0, 0)); root.setBounds_(CGRectMake(0, 0, W, H))
    if retina:  # children laid out in points, rendered at 2x like a Retina window
        root.setSublayerTransform_(CATransform3DMakeScale(2, 2, 1))
    bg_u8 = np.zeros((H, W, 4), np.uint8); bg_u8[..., :3] = (bg * 255 + 0.5).astype(np.uint8); bg_u8[..., 3] = 255
    bg_layer = image_layer(bg_u8, W * unit, H * unit); bg_layer.setContentsScale_(1 / unit)
    root.addSublayer_(bg_layer)
    # "backdrop": what a CABackdropLayer would capture behind the pill
    patch = bg_u8[pad_y:pad_y + ph, pad_x:pad_x + pw]
    y_ca = (H - pad_y - ph) * unit  # CA origin bottom-left
    pill = image_layer(patch, pw * unit, ph * unit); pill.setContentsScale_(1 / unit)
    pill.setFrame_(CGRectMake(pad_x * unit, y_ca, pw * unit, ph * unit))
    mask = CAShapeLayer.layer(); mask.setPath_(CGPathCreateWithRoundedRect(((0, 0), (pw * unit, ph * unit)), ph * unit / 2, ph * unit / 2, None))
    pill.setMask_(mask)
    f = CAFilter.filterWithType_("displacementMap")
    f.setValue_forKey_(cgimage_from_rgba(disp_rgba), "inputMaskImage")
    amount_units = amount * unit if "--amount-in-points" in sys.argv else amount
    f.setValue_forKey_(float(amount_units), "inputAmount")
    f.setValue_forKey_(0.5, "inputOffset")
    pill.setFilters_([f])
    root.addSublayer_(pill)
    tint = image_layer(glass.encode_tint(glass.tint_alpha(s)), pw * unit, ph * unit); tint.setContentsScale_(1 / unit)
    tint.setFrame_(CGRectMake(pad_x * unit, y_ca, pw * unit, ph * unit))
    root.addSublayer_(tint)
    rim = image_layer(rim_rgba, pw * unit, ph * unit); rim.setContentsScale_(1 / unit)
    rim.setFrame_(CGRectMake(pad_x * unit, y_ca, pw * unit, ph * unit))
    root.addSublayer_(rim)

    r = Renderer(W, H)
    out = r.render(root)

    inside = np.zeros((H, W), bool); inside[pad_y:pad_y + ph, pad_x:pad_x + pw] = maps[4]
    diff = np.abs(out - ref).max(axis=2)
    print(f"retina={retina} amount={amount_units:.2f}  inside pill: mean|diff|={diff[inside].mean():.4f} "
          f"p99={np.percentile(diff[inside], 99):.3f} max={diff[inside].max():.3f}; outside max={diff[~inside].max():.3f}")
    side = np.concatenate([ref, np.ones((H, 4, 3)), out, np.ones((H, 4, 3)), np.repeat(np.clip(diff * 4, 0, 1)[..., None], 3, axis=2)], axis=1)
    os.makedirs(out_dir, exist_ok=True)
    name = ("verify_retina_pt.png" if "--amount-in-points" in sys.argv else "verify_retina.png") if retina else "verify.png"
    g.save_png(os.path.join(out_dir, name), side)
    crop_ref = ref[pad_y - 8:pad_y + ph + 8, pad_x - 8:pad_x + 100]
    crop_out = out[pad_y - 8:pad_y + ph + 8, pad_x - 8:pad_x + 100]
    g.save_png(os.path.join(out_dir, name.replace(".png", "_zoom.png")), g.upscale(np.concatenate([crop_ref, np.ones((crop_ref.shape[0], 4, 3)), crop_out], axis=1), 3))


if __name__ == "__main__":
    main()
