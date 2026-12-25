import os
import plistlib
import tempfile
import unittest
from unittest.mock import patch

from scrivo import install_disk as disk


def info(*images):
    return plistlib.dumps({"images": [
        {"image-path": path, "writeable": rw, "system-entities": [{}, {"mount-point": point}]}
        for path, rw, point in images]})


class DiskTests(unittest.TestCase):
    def test_only_our_read_only_dmg(self):
        data = info(("/d/Scrivo.dmg", False, "/Volumes/Scrivo"),
                    ("/d/Scrivo.dmg", False, "/Volumes/Scrivo 1"),
                    ("/d/Scrivo.dmg", True, "/Volumes/Scrivo 2"),
                    ("/d/Notes.dmg", False, "/Volumes/Scrivo Notes"),
                    ("/d/x.sparsebundle", False, "/Volumes/Scrivo"))
        self.assertEqual(disk.mounted(lambda *_: data), ["/Volumes/Scrivo", "/Volumes/Scrivo 1"])

    def test_where_it_may_run(self):
        self.assertTrue(disk.outside_applications("/Volumes/Scrivo/Scrivo.app"))
        self.assertTrue(disk.outside_applications("/private/var/x/AppTranslocation/A/d/Scrivo.app"))
        for path in ("/Applications/Scrivo.app", "/Users/a/dist/Scrivo.app", None):
            self.assertFalse(disk.outside_applications(path))

    def test_ejects_once_per_version_from_applications_only(self):
        from tests.test_ducking import Store
        store, calls = Store(), []
        with patch.object(disk, "packaged_app_bundle_path", return_value="/Users/a/Scrivo.app"):
            disk.eject_after_install(store, lambda: calls.append(1))
        self.assertEqual(calls, [])
        with patch.object(disk, "packaged_app_bundle_path", return_value="/Applications/Scrivo.app"):
            disk.eject_after_install(store, lambda: calls.append(1))
            disk.eject_after_install(store, lambda: calls.append(1))
        self.assertEqual(calls, [1])

    def folder(self, *apps):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for path, text in apps:
            os.makedirs(os.path.join(tmp.name, path))
            with open(os.path.join(tmp.name, path, "v"), "w") as f:
                f.write(text)
        return tmp.name

    def install(self, root, fail=None, quit_others=lambda: None):
        def run(*args):
            if fail and fail in args[0]:
                raise OSError(fail)
            if "ditto" in args[0]:
                import shutil
                shutil.copytree(args[1], args[2])
        return disk.install(root + "/disk/S.app", root + "/apps", run, quit_others)

    def version(self, root):
        with open(root + "/apps/S.app/v") as f:
            return f.read()

    def test_installs_new_and_replaces_old(self):
        for extra in ((), (("apps/S.app", "old"),)):
            root = self.folder(("disk/S.app", "new"), *extra)
            os.makedirs(root + "/apps", exist_ok=True)
            self.assertEqual(self.install(root), root + "/apps/S.app")
            self.assertEqual(self.version(root), "new")
            self.assertEqual(os.listdir(root + "/apps"), ["S.app"])

    def test_old_version_survives_any_failure(self):
        def stuck():
            raise TimeoutError
        for options in ({"fail": "ditto"}, {"fail": "codesign"}, {"quit_others": stuck}):
            root = self.folder(("disk/S.app", "new"), ("apps/S.app", "old"))
            with self.assertRaises(OSError):
                self.install(root, **options)
            self.assertEqual(self.version(root), "old")
            self.assertEqual(os.listdir(root + "/apps"), ["S.app"])

    def test_where_it_installs(self):
        root = self.folder(("apps/S.app", "old"))
        self.assertEqual(disk.applications("S.app", root + "/apps", root + "/home"), root + "/apps")
        with patch.object(disk.os, "access", return_value=False):
            with self.assertRaises(PermissionError):
                disk.applications("S.app", root + "/apps", root + "/home")
            self.assertEqual(disk.applications("T.app", root + "/apps", root + "/home"), root + "/home")

    def test_a_busy_disk_is_retried_and_does_not_keep_the_others(self):
        disks, tries = ["/Volumes/Scrivo", "/Volumes/Scrivo 1"], []

        def run(*args):
            if "eject" in args:
                tries.append(args[2])
                if args[2] == "/Volumes/Scrivo" and len(tries) < 4:
                    raise OSError
                disks.remove(args[2])
            return info(*(("/d/Scrivo.dmg", False, d) for d in disks))
        disk._eject(run, lambda _s: None)
        self.assertEqual(disks, [])
        self.assertEqual(tries[:2], ["/Volumes/Scrivo", "/Volumes/Scrivo 1"])


if __name__ == "__main__":
    unittest.main()
