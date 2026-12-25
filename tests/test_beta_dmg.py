"""Private disk-image release gates. No network, credentials, or real installs."""

from pathlib import Path
import plistlib
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import package_beta as dmg
from scrivo import STABLE_BUNDLE_IDENTIFIER


class BetaImageTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.app = self.root / dmg.APP
        self.info = self.app / "Contents/Info.plist"
        self.info.parent.mkdir(parents=True)
        self.metadata = {
            "CFBundleIdentifier": dmg.BETA_BUNDLE_IDENTIFIER,
            "CFBundleName": dmg.BETA_NAME,
            "CFBundleDisplayName": dmg.BETA_NAME,
            "CFBundleShortVersionString": dmg.__version__,
            "CFBundleVersion": dmg.BETA_BUILD,
        }
        self.info.write_bytes(plistlib.dumps(self.metadata))
        self.image = self.root / "staging.dmg"
        self.output = self.root / "private.dmg"
        self.expected = ("team", "app-digest")
        self.signed = self.enterContext(patch.object(dmg, "signed_by", return_value=self.expected))
        self.run = self.enterContext(patch.object(dmg, "run"))

    def test_only_this_beta_can_be_packaged(self):
        self.assertEqual(dmg.check_app(self.app), self.expected)
        for key, value in [
            ("CFBundleIdentifier", STABLE_BUNDLE_IDENTIFIER),
            ("CFBundleName", "Scrivo"),
            ("CFBundleDisplayName", "Scrivo"),
            ("CFBundleVersion", "0"),
            ("CFBundleShortVersionString", "0.0"),
            ("SUFeedURL", "public"),
            ("SUEnableAutomaticChecks", False),
            ("SUPublicEDKey", "placeholder"),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.info.write_bytes(plistlib.dumps({**self.metadata, key: value}))
                dmg.check_app(self.app)
        self.info.write_bytes(plistlib.dumps(self.metadata))
        (self.app / "Contents/Frameworks/Sparkle.framework").mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "updater"):
            dmg.check_app(self.app)

    def test_image_creation_stages_only_app(self):
        def command(tool, *args):
            if tool == "ditto":
                shutil.copytree(*args)
                return
            self.assertEqual(tool, "hdiutil")
            if args[0] == "convert":
                self.assertEqual(args[args.index("-format") + 1], "UDZO")
            if args[0] != "create":
                return
            folder = args[args.index("-srcfolder") + 1]
            self.assertEqual({p.name for p in folder.iterdir()}, {dmg.APP})
            self.assertEqual(args[args.index("-volname") + 1], dmg.BETA_NAME)
            self.assertEqual(args[args.index("-format") + 1], "UDRW")
            self.assertNotIn("-ov", args)

        self.run.side_effect = command
        with patch.object(dmg, "layout") as layout:
            dmg.make_disk(self.app, self.image)
            layout.assert_called_once()
        self.assertEqual([c.args[1] for c in self.run.call_args_list if c.args[0] == "hdiutil"],
                         ["create", "attach", "detach", "convert"])

    def test_changed_app_fails_and_mount_is_detached(self):
        with patch.object(dmg, "check_window"), patch.object(dmg, "check_app", return_value=("team", "other")):
            with self.assertRaisesRegex(ValueError, "differ"):
                dmg.verify_disk(self.image, self.expected)
        verify, attach, detach = [call.args for call in self.run.call_args_list]
        self.assertEqual(verify, ("hdiutil", "verify", self.image))
        self.assertIn("-readonly", attach)
        self.assertIn("-nobrowse", attach)
        self.assertEqual(detach, ("hdiutil", "detach", attach[attach.index("-mountpoint") + 1]))

    def test_no_overwrites(self):
        self.output.write_bytes(b"previous")
        with self.assertRaises(ValueError):
            dmg.make_disk(self.app, self.output)
        with self.assertRaises(ValueError):
            dmg.finish(self.image, self.output, self.expected)
        self.assertEqual(self.output.read_bytes(), b"previous")
        self.run.assert_not_called()

    def test_release_stops_at_each_failed_gate(self):
        self.image.write_bytes(b"test disk")
        for gate in ("team", "xcrun", "spctl", "layout", None):
            def command(tool, *args):
                if tool == "ditto":
                    shutil.copyfile(*args)
                if tool == gate:
                    raise ValueError(tool)

            self.run.side_effect = command
            self.signed.return_value = ("other" if gate == "team" else "team", "disk-digest")
            with self.subTest(gate=gate), patch.object(dmg, "verify_disk") as mounted:
                if gate == "layout":
                    mounted.side_effect = ValueError("layout")
                if gate:
                    with self.assertRaises(ValueError):
                        dmg.finish(self.image, self.output, self.expected)
                    self.assertFalse(self.output.exists())
                else:
                    dmg.finish(self.image, self.output, self.expected)
                    mounted.assert_called_once()
                    self.assertEqual(self.output.read_bytes(), b"test disk")
                    self.assertFalse(self.image.samefile(self.output))


if __name__ == "__main__":
    unittest.main()
