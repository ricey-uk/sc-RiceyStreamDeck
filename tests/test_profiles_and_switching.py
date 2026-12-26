"""Tests for multi-deck profiles, telemetry page switching, installer safety, and bundle confinement.

Run from the repository root:  python3 -m unittest discover -s tests
"""

from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO_ROOT, "streamcontroller"))

from uk_ricey_SCRiceyStreamDeck import bridge as bridge_mod  # noqa: E402
from uk_ricey_SCRiceyStreamDeck import metadata as meta_mod  # noqa: E402


class DeviceDetectionAndPageMappingTests(unittest.TestCase):
    def test_detect_device_type_distinguishes_all_stream_deck_models(self):
        detect = meta_mod.detect_device_type
        self.assertEqual(detect("Stream Deck MK.2", 5, 3, 0), 0)
        self.assertEqual(detect("Stream Deck Original", 5, 3, 0), 0)
        self.assertEqual(detect("Stream Deck Mini", 3, 2, 0), 1)
        self.assertEqual(detect("Stream Deck XL", 8, 4, 0), 2)
        self.assertEqual(detect("Stream Deck Mobile", 5, 3, 0), 3)
        self.assertEqual(detect("Stream Deck +", 4, 2, 4), 7)
        self.assertEqual(detect("Stream Deck Plus", 4, 2, 4), 7)
        self.assertEqual(detect("Stream Deck Neo", 4, 2, 0), 9)
        self.assertEqual(detect("Unknown 4x2", 4, 2, 0), 9)
        self.assertEqual(detect("Unknown 4x2", 4, 2, 4), 7)
        self.assertEqual(detect("Virtual Stream Deck", 3, 4, 0), 11)
        self.assertEqual(detect("Galleon 100 SD", 3, 4, 4), 12)
        self.assertEqual(detect("Stream Deck + XL", 9, 4, 6), 13)
        self.assertEqual(detect("Stream Deck Plus XL", 9, 4, 6), 13)

    def test_page_resolution_matches_every_profile_never_mixing_xl_or_plus_with_mk2(self):
        res = meta_mod.streamcontroller_page_for_profile
        # MK.2
        self.assertEqual(res("StarDeck MK2", 0), "SC-RiceyStreamDeck - Flight")
        self.assertEqual(res("StarDeck MK2", 1), "SC-RiceyStreamDeck - Ship")
        self.assertEqual(res("StarDeck MK2", 2), "SC-RiceyStreamDeck - On Foot")
        self.assertEqual(res("StarDeck MK2", 4), "SC-RiceyStreamDeck - Mining")
        # XL (On Foot is index 4, Ship Weapons is 2, Ship IFCS is 3, Scanning is 8)
        self.assertEqual(res("StarDeck XL", 2), "SC-RiceyStreamDeck XL - Ship Weapons")
        self.assertEqual(res("StarDeck XL", 3), "SC-RiceyStreamDeck XL - Ship IFCS")
        self.assertEqual(res("StarDeck XL", 4), "SC-RiceyStreamDeck XL - On Foot")
        self.assertEqual(res("StarDeck XL", 6), "SC-RiceyStreamDeck XL - Mining")
        self.assertEqual(res("StarDeck XL", 7), "SC-RiceyStreamDeck XL - Salvage")
        self.assertEqual(res("StarDeck XL", 8), "SC-RiceyStreamDeck XL - Scanning")
        self.assertIsNone(res("StarDeck XL", 9))
        # Plus (On Foot is index 1, Mining is 2, Salvage is 3, Scanning is 4)
        self.assertEqual(res("StarDeck Plus", 0), "SC-RiceyStreamDeck Plus - Flight")
        self.assertEqual(res("StarDeck Plus", 1), "SC-RiceyStreamDeck Plus - On Foot")
        self.assertEqual(res("StarDeck Plus", 2), "SC-RiceyStreamDeck Plus - Mining")
        self.assertEqual(res("StarDeck Plus", 3), "SC-RiceyStreamDeck Plus - Salvage")
        self.assertEqual(res("StarDeck Plus", 4), "SC-RiceyStreamDeck Plus - Scanning")
        self.assertIsNone(res("StarDeck Plus", 5))
        # Plus XL
        self.assertEqual(res("StarDeck Plus XL", 4), "SC-RiceyStreamDeck Plus XL - On Foot")
        self.assertEqual(res("StarDeck Plus XL", 8), "SC-RiceyStreamDeck Plus XL - Scanning")

    def test_generated_streamcontroller_pages_exist_for_all_9_models(self):
        pages_root = os.path.join(REPO_ROOT, "streamcontroller", "pages")
        if not os.path.isdir(pages_root):
            self.skipTest("streamcontroller/pages not generated (run ./build.sh first)")
        for profile_name, spec in meta_mod.PROFILE_SPECS.items():
            deck_dir = os.path.join(pages_root, spec["id"])
            self.assertTrue(os.path.isdir(deck_dir), f"missing {deck_dir}")
            for idx, page in enumerate(spec["pages"]):
                stem = meta_mod.streamcontroller_page_for_profile(profile_name, idx)
                path = os.path.join(deck_dir, f"{stem}.json")
                self.assertTrue(os.path.isfile(path), f"missing generated page {path}")
                data = json.load(open(path, "r", encoding="utf-8"))
                self.assertIn("keys", data)
                if spec["encoders"] > 0:
                    self.assertIn("dials", data, f"expected dials on {profile_name} {page}")

    def test_generated_opendeck_profiles_valid_for_all_9_models(self):
        od_root = os.path.join(REPO_ROOT, "opendeck", "profiles")
        if not os.path.isdir(od_root):
            self.skipTest("opendeck/profiles not generated (run ./build.sh first)")
        expected_sizes = {
            "mk2": (15, 0, 0),
            "mini": (6, 0, 0),
            "xl": (32, 0, 0),
            "mobile": (15, 0, 0),
            "plus": (8, 4, 0),
            "neo": (10, 0, 1),
            "virtual": (12, 0, 0),
            "galleon": (12, 4, 0),
            "plus-xl": (36, 6, 0),
        }
        for profile_name, spec in meta_mod.PROFILE_SPECS.items():
            deck_id = spec["id"]
            group_dir = os.path.join(od_root, deck_id, "SC-RiceyStreamDeck")
            self.assertTrue(os.path.isdir(group_dir), f"missing {group_dir}")
            exp_keys, exp_sliders, exp_infobars = expected_sizes[deck_id]

            # Auto.json checks
            auto_path = os.path.join(group_dir, "Auto.json")
            self.assertTrue(os.path.isfile(auto_path), f"missing {auto_path}")
            auto = json.load(open(auto_path, "r", encoding="utf-8"))
            self.assertEqual(len(auto["keys"]), exp_keys, deck_id)
            self.assertEqual(len(auto["sliders"]), exp_sliders, deck_id)
            self.assertEqual(len(auto["infobars"]), exp_infobars, deck_id)
            for k in auto["keys"][: spec["columns"] * spec["rows"]]:
                self.assertEqual(k["action"]["uuid"], "com.cloudimperiumgames.stardeck.auto-slot")
                self.assertTrue(k["action"]["disable_automatic_states"])
                self.assertEqual(len(k["states"]), 5)
                self.assertEqual(k["settings"]["slot_profile"], profile_name)
                self.assertEqual(k["settings"]["slot_controller"], "Keypad")
            for idx, s in enumerate(auto["sliders"]):
                self.assertEqual(s["context"], f"Encoder.{idx}.0")
                self.assertEqual(s["settings"]["slot_profile"], profile_name)
                self.assertEqual(s["settings"]["slot_controller"], "Encoder")
                self.assertIsNotNone(s["action"]["encoder"])
                self.assertEqual(s["action"]["encoder"]["layout"], "layouts/instruments.json")

            # Static page checks
            page_stems = set(spec["pages"])
            for page in spec["pages"]:
                p_path = os.path.join(group_dir, f"{page}.json")
                self.assertTrue(os.path.isfile(p_path), f"missing {p_path}")
                prof = json.load(open(p_path, "r", encoding="utf-8"))
                self.assertEqual(len(prof["keys"]), exp_keys)
                self.assertEqual(len(prof["sliders"]), exp_sliders)
                for k in prof["keys"]:
                    if k and k["action"]["uuid"] == "com.amansprojects.starterpack.switchprofile":
                        self.assertTrue(k["action"]["icon"].endswith("icons/switchProfile.png"))
                        target = k["settings"]["profile"].removeprefix("SC-RiceyStreamDeck/")
                        self.assertIn(target, page_stems, f"{deck_id}/{page} targets missing {target}")


class SecurityAndInstallerHardeningTests(unittest.TestCase):
    def test_resolve_image_path_blocks_traversal_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = os.path.join(tmp, "bundle")
            outside = os.path.join(tmp, "secret.png")
            os.makedirs(bundle)
            with open(outside, "wb") as fh:
                fh.write(b"\x89PNG\r\n\x1a\n")
            os.symlink(outside, os.path.join(bundle, "escape.png"))
            inside = os.path.join(bundle, "ok.png")
            with open(inside, "wb") as fh:
                fh.write(b"\x89PNG\r\n\x1a\n")

            meta = meta_mod.BundleMetadata(bundle)
            self.assertEqual(meta.resolve_image_path("ok.png"), os.path.realpath(inside))
            self.assertIsNone(meta.resolve_image_path("../secret.png"))
            self.assertIsNone(meta.resolve_image_path("escape.png"))

    def test_inspector_escapes_banner_and_sets_security_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            pi_dir = os.path.join(tmp, "bundle", "propertyinspector")
            os.makedirs(pi_dir)
            with open(os.path.join(pi_dir, "pi.html"), "w", encoding="utf-8") as fh:
                fh.write("<html><body>PI</body></html>")
            with open(os.path.join(tmp, "bundle", "manifest.json"), "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "Actions": [
                            {
                                "UUID": "com.cloudimperiumgames.stardeck.trigger",
                                "Name": "<img src=x onerror=alert(1)>",
                            }
                        ]
                    },
                    fh,
                )
            b = bridge_mod.StarDeckBridge(tmp, lambda: {}, lambda _s: None)
            b.start()
            try:
                b.register_slot(
                    context="ctx-xss",
                    action_uuid="com.cloudimperiumgames.stardeck.trigger",
                    column=0,
                    row=0,
                    settings={},
                    on_visual=lambda *_a: None,
                    on_settings=lambda *_a: None,
                )
                conn = http.client.HTTPConnection("127.0.0.1", b._http_port, timeout=5)
                conn.request("GET", "/propertyinspector/inspector.html?context=ctx-xss")
                resp = conn.getresponse()
                body = resp.read().decode("utf-8")
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")
                self.assertEqual(resp.getheader("Referrer-Policy"), "no-referrer")
                self.assertNotIn("<img src=x onerror=alert(1)>", body)
                self.assertIn("&lt;img src=x onerror=alert(1)&gt;", body)
                conn.close()
            finally:
                b.stop()

    def test_opendeck_installer_autodetects_models_and_rejects_traversal(self):
        installer = os.path.join(REPO_ROOT, "opendeck", "install.sh")
        plugin_bin = os.path.join(REPO_ROOT, "opendeck", "uk.ricey.sc-riceystreamdeck.sdPlugin", "sc-streamdeck")
        if not os.path.isfile(plugin_bin):
            self.skipTest("OpenDeck bundle not staged (run ./build.sh first)")

        with tempfile.TemporaryDirectory() as tmp:
            # Traversal rejection checks
            bad_dev = subprocess.run(
                [installer, "--config", tmp, "--device", "../escape"],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(bad_dev.returncode, 0)
            bad_model = subprocess.run(
                [installer, "--config", tmp, "--model", "../escape"],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(bad_model.returncode, 0)

            # Auto-detection across MK2, XL, Plus, Neo, Plus XL, Mini
            samples = {
                "sd-MK2": (15, 0, "StarDeck MK2"),
                "sd-XL": (32, 0, "StarDeck XL"),
                "sd-PLUS": (8, 4, "StarDeck Plus"),
                "sd-NEO": (10, 0, "StarDeck Neo"),
                "sd-PLUSXL": (36, 6, "StarDeck Plus XL"),
                "sd-MINI": (6, 0, "StarDeck Mini"),
            }
            for dev_id, (klen, slen, _) in samples.items():
                d = os.path.join(tmp, "profiles", dev_id)
                os.makedirs(d)
                with open(os.path.join(d, "Default.json"), "w", encoding="utf-8") as fh:
                    json.dump({"keys": [None] * klen, "sliders": [None] * slen, "infobars": []}, fh)

            res = subprocess.run([installer, "--config", tmp], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            for dev_id, (klen, slen, expected_profile) in samples.items():
                auto_path = os.path.join(tmp, "profiles", dev_id, "SC-RiceyStreamDeck", "Auto.json")
                self.assertTrue(os.path.isfile(auto_path), f"missing {auto_path}")
                auto = json.load(open(auto_path, "r", encoding="utf-8"))
                self.assertEqual(len(auto["keys"]), klen, dev_id)
                self.assertEqual(len(auto["sliders"]), slen, dev_id)
                self.assertEqual(auto["keys"][0]["settings"]["slot_profile"], expected_profile, dev_id)

            # Re-running installer without --reset-profiles must preserve user-edited pages
            edited_flight = os.path.join(tmp, "profiles", "sd-MK2", "SC-RiceyStreamDeck", "Flight.json")
            with open(edited_flight, "w", encoding="utf-8") as fh:
                json.dump({"keys": [{"custom_marker": True}] + [None] * 14, "sliders": [], "infobars": []}, fh)
            res2 = subprocess.run([installer, "--config", tmp], capture_output=True, text=True)
            self.assertEqual(res2.returncode, 0, res2.stderr)
            preserved = json.load(open(edited_flight, "r", encoding="utf-8"))
            self.assertEqual(preserved["keys"][0], {"custom_marker": True})

            # --reset-profiles restores factory defaults
            res3 = subprocess.run(
                [installer, "--config", tmp, "--device", "sd-MK2", "--reset-profiles"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res3.returncode, 0, res3.stderr)
            restored = json.load(open(edited_flight, "r", encoding="utf-8"))
            self.assertNotIn("custom_marker", restored["keys"][0] or {})

    def test_streamcontroller_installer_supports_deck_filter_and_rejects_bad_deck(self):
        installer = os.path.join(REPO_ROOT, "streamcontroller", "install.sh")
        plugin_bin = os.path.join(REPO_ROOT, "streamcontroller", "uk_ricey_SCRiceyStreamDeck", "bin", "sc-streamdeck")
        if not os.path.isfile(plugin_bin):
            self.skipTest("StreamController bundle not staged (run ./build.sh first)")

        with tempfile.TemporaryDirectory() as tmp:
            bad = subprocess.run([installer, "--data-dir", tmp, "--deck", "../evil"], capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)

            res = subprocess.run([installer, "--data-dir", tmp, "--deck", "xl"], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            onfoot = os.path.join(tmp, "pages", "SC-RiceyStreamDeck XL - On Foot.json")
            self.assertTrue(os.path.isfile(onfoot))
            self.assertFalse(os.path.isfile(os.path.join(tmp, "pages", "SC-RiceyStreamDeck - Flight.json")))

            # Re-running preserves user-edited pages; --reset-pages restores factory defaults
            with open(onfoot, "w", encoding="utf-8") as fh:
                json.dump({"keys": {"custom_marker": True}}, fh)
            res2 = subprocess.run([installer, "--data-dir", tmp, "--deck", "xl"], capture_output=True, text=True)
            self.assertEqual(res2.returncode, 0, res2.stderr)
            self.assertEqual(json.load(open(onfoot, "r", encoding="utf-8")), {"keys": {"custom_marker": True}})

            res3 = subprocess.run(
                [installer, "--data-dir", tmp, "--deck", "xl", "--reset-pages"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res3.returncode, 0, res3.stderr)
            self.assertNotIn("custom_marker", json.load(open(onfoot, "r", encoding="utf-8")).get("keys", {}))


if __name__ == "__main__":
    unittest.main()
