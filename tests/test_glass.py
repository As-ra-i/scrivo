"""Tests for the physical glass model (scrivo/glass.py)."""

import unittest

import numpy as np

from scrivo import glass


class TestGlassMaps(unittest.TestCase):
    def test_clear_preset_transmits_background_and_bends_only_edges(self):
        for s in (1, 2):
            (disp, amount), tint, rim = glass.clear_capsule(s)
            h, w = tint.shape[:2]
            self.assertEqual((w, h), (132 * s, 40 * s))
            transmission = (1 - tint[..., 3] / 255) * (1 - rim[..., 3] / 255)
            self.assertGreater(transmission[h // 2, w // 2], 0.92)
            self.assertLess(transmission[0, w // 2], 0.35)
            self.assertAlmostEqual(amount / s, 16, delta=0.2)
            self.assertEqual(tuple(disp[h // 2, w // 2, :2]), (128, 128))

    def setUp(self):
        self.scale = 2.0
        self.dx, self.dy, self.fresnel, self.env, self.inside = glass.glass_maps(
            self.scale, 1.5, 12.0, 14.0)

    def test_plateau_and_outside_are_undisplaced(self):
        h, w = self.inside.shape
        cy, cx = h // 2, w // 2
        self.assertEqual(self.dx[cy, cx], 0.0)
        self.assertEqual(self.dy[cy, cx], 0.0)
        self.assertEqual(np.abs(self.dx[~self.inside]).max(), 0.0)
        self.assertEqual(self.fresnel[~self.inside].max(), 0.0)

    def test_displacement_points_inward_and_blends_into_plateau(self):
        h, w = self.inside.shape
        row = h // 2
        # left fillet band: pixels near the left rim must be displaced to the right (inward)
        band = self.dx[row, :int(14 * self.scale)]
        self.assertGreater(band.max(), 2.0)
        self.assertTrue(np.all(band >= 0))
        self.assertEqual(self.dx[row, int(14 * self.scale) + 1], 0.0)
        # Curvature-continuous edge: the displacement fades into the plateau
        # gently (no crease). 2pt inside the band it is already below 10% of
        # the peak; a quarter-ellipse (p=2) profile fails this with ~25%.
        near_plateau = band[-int(2 * self.scale)]
        self.assertLess(near_plateau, band.max() * 0.10)
        dx_p2 = glass.glass_maps(self.scale, 1.5, 12.0, 14.0, exponent=2.0)[0][row, :int(14 * self.scale)]
        self.assertGreater(dx_p2[-int(2 * self.scale)], dx_p2.max() * 0.10)

    def test_symmetry(self):
        np.testing.assert_allclose(self.dx, -self.dx[:, ::-1], atol=1e-9)
        np.testing.assert_allclose(self.dy, -self.dy[::-1, :], atol=1e-9)

    def test_fresnel_bounded_and_strongest_at_grazing_rim(self):
        self.assertLessEqual(self.fresnel.max(), 1.0)
        h, w = self.inside.shape
        row = h // 2
        inside_cols = np.nonzero(self.inside[row])[0]
        edge, mid = inside_cols[0], (inside_cols[0] + inside_cols[-1]) // 2
        self.assertGreater(self.fresnel[row, edge], self.fresnel[row, mid])
        self.assertEqual(self.fresnel[row, mid], glass.fresnel_unpolarized(np.array(0.0), 1.5))

    def test_encode_displacement_roundtrip(self):
        rgba, amount = glass.encode_displacement(self.dx, self.dy)
        self.assertEqual(rgba.dtype, np.uint8)
        self.assertTrue(np.all(rgba[..., 2] == 255))
        dec_x = (rgba[..., 0] / 255.0 - 0.5) * amount
        dec_y = -(rgba[..., 1] / 255.0 - 0.5) * amount  # CA y is up
        step = amount / 255.0
        self.assertLess(np.abs(dec_x - self.dx).max(), step)
        self.assertLess(np.abs(dec_y - self.dy).max(), step)
        self.assertGreaterEqual(amount, 2 * np.hypot(self.dx, self.dy).max())

    def test_tint_follows_path_length(self):
        a = glass.tint_alpha(self.scale, 1.5, 12.0, 14.0)
        h, w = a.shape
        self.assertEqual(a[~self.inside].max(), 0.0)
        plateau = a[h // 2, w // 2]
        self.assertAlmostEqual(plateau, glass.TINT_ABSORPTION, places=6)
        # thinner glass at the rim absorbs less; nothing absorbs more than the plateau by much
        row = a[h // 2]
        first = np.nonzero(row)[0][0]
        self.assertLess(row[first], plateau)
        self.assertLessEqual(a.max(), plateau * 1.05)
        rgba = glass.encode_tint(a)
        self.assertTrue(np.all(rgba[..., 0] <= rgba[..., 3]))

    def test_encode_rim_is_premultiplied(self):
        rgba = glass.encode_rim(self.fresnel, self.env)
        self.assertTrue(np.all(rgba[..., 0] <= rgba[..., 3]))

    def test_highlight_follows_capsule_at_both_scales(self):
        for scale in (1, 2):
            _, _, r, env, _ = glass.glass_maps(scale, 1.5, 12, 14)
            alpha, _ = glass.highlights(r, env, scale)
            h, w = alpha.shape
            self.assertEqual(alpha[0, 0], 0)
            self.assertGreater(alpha[0, w // 2], alpha[-1, w // 2])
            self.assertGreater(alpha[-1, w // 2], alpha[h // 2, w // 2])
            self.assertGreater(glass.capsule_tint(scale)[h // 2, w // 2], 0.5)


if __name__ == "__main__":
    unittest.main()


class TestSeams(unittest.TestCase):
    def test_uniform_background_has_no_inner_seam(self):
        """Through a slab over a flat background nothing may change abruptly
        except at the physical rim: no visible line where the fillet meets the
        plateau. Before 2026-09-06 the reflection term stepped by 0.018 there
        (normalised horizontal reflection component, undefined on the plateau)."""
        scale = 2.0
        pad = 20
        w, h = int(glass.W_PT * scale) + 2 * pad, int(glass.H_PT * scale) + 2 * pad
        bg = np.full((h, w, 3), 0.85)
        out = glass.render(bg, pad, pad, scale, 1.5, 12.0, 14.0)[..., 1]
        inside = glass.glass_maps(scale, 1.5, 12.0, 14.0)[4]
        mask = np.zeros((h, w), bool)
        mask[pad:pad + inside.shape[0], pad:pad + inside.shape[1]] = inside
        for _ in range(4):  # erode: ignore the real glass edge
            mask = mask & np.roll(mask, 1, 0) & np.roll(mask, -1, 0) & np.roll(mask, 1, 1) & np.roll(mask, -1, 1)
        step_y = np.abs(np.diff(out, axis=0))[mask[1:] & mask[:-1]].max()
        step_x = np.abs(np.diff(out, axis=1))[mask[:, 1:] & mask[:, :-1]].max()
        self.assertLess(max(step_x, step_y), 0.008, f"visible seam: steps {step_x:.4f}/{step_y:.4f}")
