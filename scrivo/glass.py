"""Physically-based glass model for the recording pill.

Viewer looks straight down at a self-luminous screen through a flat glass slab
whose outline is a capsule and whose edge is a quarter-ellipse fillet.
Per pixel, Snell refraction at the sloped fillet bends the sight line toward
the interior, so the screen pixel seen is displaced inward by h * tan(delta);
Fresnel reflectance at grazing angles adds a specular rim. The panel adds
a backdrop blur, a cool tint and a soft directional highlight.

Only numpy is required; the app calls glass_maps() at startup and the offline
renderer in scripts/glass_sim.py reuses the same functions.
"""
import numpy as np

# Defaults chosen from the scripts/glass_sim.py sweep (2026-09-06).
REFRACTIVE_INDEX = 1.5
SLAB_THICKNESS_PT = 12.0
FILLET_WIDTH_PT = 14.0
# Edge profile exponent p of the superellipse (t^p + (h/T)^p = 1). p = 2 is a
# quarter ellipse: tangent to the plateau but with a curvature jump there, which
# shows up as a crease (the band reads like a chamfer). p > 2 makes the slope
# start from zero smoothly (curvature-continuous), a rounded lip.
FILLET_EXPONENT = 3.0
# Tint: Beer-Lambert absorption along the path through the glass,
# transmittance = exp(-mu * path). TINT_ABSORPTION is the absorption over the
# full slab thickness at normal incidence;
# it fades to zero where the slab thins out at the rim. TINT_COLOR is the
# colour the absorbed light is replaced with (dark smoke with a cool cast).
TINT_ABSORPTION = 0.68
TINT_COLOR = (0.085, 0.135, 0.235)

W_PT, H_PT = 132, 40
CORNER_PT = H_PT / 2  # capsule
BLUR_PT = 1.2


def clear_capsule(scale, width=W_PT):
    """Clear preset A. Bend only the outer 11 points, leaving the centre readable."""
    w, h = round(width * scale), round(H_PT * scale)
    y, x = np.mgrid[:h, :w] + 0.5
    depth, ux, uy = capsule_inward_distance(x, y, w, h)
    inside = depth >= 0
    d = np.maximum(depth / scale, 0)
    bend = 8 * scale * np.maximum(0, 1 - d / 11) ** 2 * inside
    light = 1 - y / h
    edge = np.exp(-d / 0.74)
    wash = 0.018 + 0.115 * light ** 3 + 0.06 * np.exp(-d / 3)
    reflection = np.minimum(0.98, wash + edge * (0.45 + 0.5 * light))
    stroke = 0.48 * np.clip((0.85 - d) * scale + 0.5, 0, 1)
    reflection = (1 - (1 - reflection) * (1 - stroke)) * inside
    tint = encode_tint(inside * 0.035, (235 / 255, 247 / 255, 1))
    return encode_displacement(ux * bend, uy * bend), tint, encode_rim(reflection, 1.0)


def capsule_inward_distance(xs, ys, w, h):
    """Signed inward distance (px) to a capsule outline of size w x h, plus the
    unit vector pointing inward (toward the capsule axis)."""
    r = h / 2
    ax0, ax1, ay = r, w - r, h / 2
    cx = np.clip(xs, ax0, ax1)
    dx, dy = xs - cx, ys - ay
    dist = np.sqrt(dx * dx + dy * dy)
    d_in = r - dist
    eps = 1e-9
    ux, uy = -dx / (dist + eps), -dy / (dist + eps)
    return d_in, ux, uy


def height_and_slope(d_in, thick, fillet, exponent=FILLET_EXPONENT):
    """Superellipse fillet: h = T*(1 - t^p)^(1/p), t = (w-d)/w for 0<d<w, T beyond.

    p = 2 is the quarter ellipse; larger p keeps the top flat longer and blends
    into the plateau with zero curvature (no visible crease)."""
    p = float(exponent)
    h = np.zeros_like(d_in)
    dh = np.zeros_like(d_in)  # dh/dd (positive: rises inward)
    inside = d_in > 0
    plateau = d_in >= fillet
    band = inside & ~plateau
    h[plateau] = thick
    t = (fillet - d_in[band]) / fillet  # 1 at rim -> 0 at plateau
    base = np.clip(1 - t ** p, 1e-9, None)
    h[band] = thick * base ** (1 / p)
    dh[band] = thick * t ** (p - 1) * base ** (1 / p - 1) / fillet
    return h, dh, inside


def fresnel_unpolarized(alpha, n):
    s = np.sin(alpha)
    ct = np.sqrt(np.clip(1 - (s / n) ** 2, 0, None))
    ci = np.cos(alpha)
    rs = ((ci - n * ct) / (ci + n * ct)) ** 2
    rp = ((ct - n * ci) / (ct + n * ci)) ** 2
    return 0.5 * (rs + rp)


def bilinear(img, xs, ys):
    hgt, wid = img.shape[:2]
    xs = np.clip(xs, 0, wid - 1.001)
    ys = np.clip(ys, 0, hgt - 1.001)
    x0 = np.floor(xs).astype(int); y0 = np.floor(ys).astype(int)
    fx = (xs - x0)[..., None]; fy = (ys - y0)[..., None]
    a = img[y0, x0]; b = img[y0, x0 + 1]; c = img[y0 + 1, x0]; d = img[y0 + 1, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def _slab(scale, n, thick_pt, fillet_pt, exponent):
    """Geometry shared by the maps: inward unit vector, height, slope angle
    alpha, in-glass ray angle delta, inside mask."""
    w, h = int(W_PT * scale), int(H_PT * scale)
    ys, xs = np.mgrid[0:h, 0:w].astype(float) + 0.5
    d_in, ux, uy = capsule_inward_distance(xs, ys, w, h)
    hh, dh, inside = height_and_slope(d_in, thick_pt * scale, fillet_pt * scale, exponent)
    alpha = np.arctan(dh)
    theta = np.arcsin(np.sin(alpha) / n)
    delta = alpha - theta
    return ux, uy, hh, alpha, delta, inside


def tint_alpha(scale, n=REFRACTIVE_INDEX, thick_pt=SLAB_THICKNESS_PT, fillet_pt=FILLET_WIDTH_PT,
               exponent=FILLET_EXPONENT, absorption=TINT_ABSORPTION):
    """Per-pixel fraction of light absorbed on the way through the glass.

    Beer-Lambert: transmittance = exp(-mu * path) with path = h / cos(delta)
    (the refracted ray crosses the slab obliquely inside the fillet). mu is set
    so that the flat slab absorbs `absorption` at normal incidence."""
    _ux, _uy, hh, _alpha, delta, inside = _slab(scale, n, thick_pt, fillet_pt, exponent)
    thick_px = thick_pt * scale
    mu = -np.log(max(1.0 - absorption, 1e-6)) / thick_px
    path = hh / np.cos(delta)
    return (1.0 - np.exp(-mu * path)) * inside


def glass_maps(scale, n, thick_pt, fillet_pt, exponent=FILLET_EXPONENT):
    """Return per-pixel (dx, dy) displacement in px, Fresnel R, env brightness,
    inside mask, for a W_PT x H_PT capsule rendered at `scale`."""
    ux, uy, hh, alpha, delta, inside = _slab(scale, n, thick_pt, fillet_pt, exponent)
    disp = hh * np.tan(delta)  # px, toward interior
    dx, dy = disp * ux, disp * uy
    R = fresnel_unpolarized(alpha, n) * inside
    # Reflection of the view ray (0,0,-1) about the surface normal. The normal
    # tilts outward (away from the interior) by alpha: N = (-u*sin a, cos a).
    nx, ny, nz = -ux * np.sin(alpha), -uy * np.sin(alpha), np.cos(alpha)
    vdotn = -nz
    rx, ry = -2 * vdotn * nx, -2 * vdotn * ny  # x/y of reflected direction
    # Environment: bright toward the top of the screen (-y), dark toward the
    # bottom, as a continuous function of the reflected unit vector. (Using the
    # normalised horizontal component instead is undefined on the flat plateau
    # and leaves a visible seam where the fillet starts.)
    up = np.clip(-ry, -1.0, 1.0)  # +1 when the reflection points up-screen
    env = 0.55 + 0.45 * up
    return dx, dy, R, env, inside


def highlights(fresnel, env, scale):
    """Fine illuminated lip, with a softer reflection toward the upper left."""
    h, w = fresnel.shape
    y, x = np.mgrid[:h, :w] + 0.5
    d, _, _ = capsule_inward_distance(x, y, w, h)
    depth = np.maximum(d / scale, 0)
    light = 1 - 0.34 * x / w - 0.66 * y / h
    edge = np.clip(d + 0.5, 0, 1) * np.clip(1.05 * scale - d + 0.5, 0, 1)
    lip = edge * (0.32 + 0.43 * light)
    sheen = (0.035 + 0.20 * light ** 2 + 0.035 * np.exp(-depth / 2.2)) * (d > 0)
    reflection = 1 - (1 - lip) * (1 - sheen)
    return reflection + (1 - reflection) * fresnel * 0.35, 0.94 + 0.06 * env


def capsule_tint(scale):
    """Keep the dark backing uniform underneath text, including near the lip."""
    alpha = tint_alpha(scale)
    return np.where(alpha > 0, 0.85 * TINT_ABSORPTION + 0.15 * alpha, 0)


def render(bg, ox, oy, scale, n, thick_pt, fillet_pt, exponent=FILLET_EXPONENT):
    """Composite the glass pill onto bg (float RGB 0..1) at pixel offset (ox, oy)."""
    dx, dy, R, env, inside = glass_maps(scale, n, thick_pt, fillet_pt, exponent)
    R, env = highlights(R, env, scale)
    h, w = inside.shape
    ys, xs = np.mgrid[0:h, 0:w].astype(float)
    refr = bilinear(bg, ox + xs + dx, oy + ys + dy)
    out = bg.copy()
    tint = capsule_tint(scale)[..., None]
    patch = refr * (1 - tint) + np.array(TINT_COLOR)[None, None, :] * tint
    patch = patch * (1 - R[..., None]) + env[..., None] * R[..., None]
    region = out[oy:oy + h, ox:ox + w]
    region[inside] = patch[inside]
    return out




def encode_displacement(dx, dy):
    """Encode (dx, dy) pixel displacements (row 0 = top, dy positive downward)
    for the window server's `displacementMap` CAFilter.

    Calibrated 2026-09-06 with CARenderer (scripts/glass_verify.py): with
    inputOffset = 0.5 the filter samples the source at
    dest + inputAmount * ((R, G) / 255 - 0.5) in CA coordinates (y up),
    bilinearly; B is the effect coverage (255 = full, 0 = nothing drawn);
    alpha is ignored. Returns (rgba uint8 HxWx4, amount) with
    amount = 2 * max |displacement|.
    """
    amount = float(max(2.0 * np.max(np.hypot(dx, dy)), 1e-3))
    rgba = np.zeros(dx.shape + (4,), np.uint8)
    rgba[..., 0] = np.clip((0.5 + dx / amount) * 255 + 0.5, 0, 255).astype(np.uint8)
    rgba[..., 1] = np.clip((0.5 - dy / amount) * 255 + 0.5, 0, 255).astype(np.uint8)
    rgba[..., 2] = 255
    rgba[..., 3] = 255
    return rgba, amount


def encode_rim(fresnel, env):
    """Specular rim as a premultiplied RGBA overlay: colour = environment
    brightness, alpha = Fresnel reflectance (row 0 = top)."""
    a = np.clip(fresnel, 0, 1)
    rgba = np.zeros(a.shape + (4,), np.uint8)
    c = np.clip(env * a * 255 + 0.5, 0, 255).astype(np.uint8)  # premultiplied
    rgba[..., 0] = c; rgba[..., 1] = c; rgba[..., 2] = c
    rgba[..., 3] = (a * 255 + 0.5).astype(np.uint8)
    return rgba


def encode_tint(alpha, color=TINT_COLOR):
    """Absorption as a premultiplied RGBA overlay (row 0 = top)."""
    a = np.clip(alpha, 0, 1)
    rgba = np.zeros(a.shape + (4,), np.uint8)
    for i in range(3):
        rgba[..., i] = np.clip(color[i] * a * 255 + 0.5, 0, 255).astype(np.uint8)
    rgba[..., 3] = (a * 255 + 0.5).astype(np.uint8)
    return rgba
