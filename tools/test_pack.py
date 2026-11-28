# SPDX-License-Identifier: GPL-2.0-only
"""Host test: pack a module from mock assets and check the ZIP layout."""
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as directory:
        d = Path(directory)
        (d / "susfs_insmod").write_bytes(b"")
        kmis = ["android12-5.10", "android15-6.6", "android17-6.18"]
        for k in kmis:
            (d / f"susfs_guard_lkm-{k}.ko").write_bytes(b"mock")
        out = d / "m.zip"
        ddk_images = d / "ddk-images.json"
        ddk_images.write_text('["ghcr.io/ylarod/ddk-min:android13-5.15-20260828@sha256:'
                              + "0" * 64 + '"]\n')
        subprocess.run([sys.executable, str(ROOT / "tools/pack_module.py"),
                        "--ko-dir", str(d), "--insmod", str(d / "susfs_insmod"),
                        "--tag", "v0.0.0-test", "--sha", "1" * 40, "--run-id", "12345",
                        "--ddk-images", str(ddk_images), "--out", str(out)], check=True)
        with zipfile.ZipFile(out) as z:
            names = set(z.namelist())
            need = {"post-fs-data.sh", "customize.sh", "kmi.sh", "early-dispatch.sh", "load.sh", "uninstall.sh", "kmis", "kmi_override", "module.prop",
                    "bin/susfs_insmod", "provenance.json", "LICENSE"} | {f"lib/susfs_guard_lkm-{k}.ko" for k in kmis}
            assert not need - names, f"missing: {need - names}"
            prop = z.read("module.prop").decode()
            assert "id=susfs_guard_lkm" in prop and "version=v0.0.0-test" in prop, prop
            assert z.read("kmis").decode().split() == kmis
            assert "early_load" not in names
            assert z.read("kmi_override") == b""
            provenance = z.read("provenance.json").decode()
            for needle in ('"github_sha": "' + "1" * 40 + '"',
                           '"github_run_id": 12345',
                           '"build_workflow": ".github/workflows/build-ddk.yml"',
                           "sha256:" + "0" * 64):
                assert needle in provenance, (needle, provenance)

        yaap_dir = d / "yaap"
        yaap_dir.mkdir()
        (yaap_dir / "susfs_guard_lkm-android17-6.1.ko").write_bytes(b"yaap mock")
        yaap_out = d / "yaap.zip"
        subprocess.run([sys.executable, str(ROOT / "tools/pack_module.py"),
                        "--ko-dir", str(yaap_dir), "--insmod", str(d / "susfs_insmod"),
                        "--tag", "yaap-test", "--sha", "2" * 40, "--run-id", "12346",
                        "--build-workflow", ".github/workflows/build-yaap.yml",
                        "--kernel-repo", "https://github.com/AkiHaza/android_kernel_oneplus_sm8650.git",
                        "--kernel-ref", "yaap-kbuild-v1-01f387a4567c-3817e757c5d1",
                        "--kernel-commit", "3" * 40,
                        "--kernel-release", "6.1.192-android14-11-@01f387a4",
                        "--modules-repo", "https://github.com/AkiHaza/android_kernel_oneplus_sm8650-modules.git",
                        "--modules-ref", "seventeen", "--modules-commit", "4" * 40,
                        "--toolchain", "https://example.invalid/clang.tar.gz",
                        "--toolchain-sha256", "5" * 64,
                        "--yaap-release-tag", "yaap-kbuild-v1-01f387a4567c-3817e757c5d1",
                        "--yaap-release-manifest-sha256", "6" * 64,
                        "--yaap-context-sha256", "7" * 64,
                        "--out", str(yaap_out)], check=True)
        with zipfile.ZipFile(yaap_out) as z:
            provenance = json.loads(z.read("provenance.json"))
            assert provenance["build_workflow"] == ".github/workflows/build-yaap.yml"
            assert provenance["kernel"] == {
                "repo": "https://github.com/AkiHaza/android_kernel_oneplus_sm8650.git",
                "ref": "yaap-kbuild-v1-01f387a4567c-3817e757c5d1",
                "commit": "3" * 40,
                "release": "6.1.192-android14-11-@01f387a4",
            }
            assert provenance["modules"]["commit"] == "4" * 40
            assert provenance["toolchain"] == {
                "url": "https://example.invalid/clang.tar.gz",
                "sha256": "5" * 64,
            }
            assert provenance["yaap_release"] == {
                "tag": "yaap-kbuild-v1-01f387a4567c-3817e757c5d1",
                "manifest_sha256": "6" * 64,
                "build_context_sha256": "7" * 64,
            }

        incomplete = subprocess.run([
            sys.executable, str(ROOT / "tools/pack_module.py"),
            "--ko-dir", str(yaap_dir), "--insmod", str(d / "susfs_insmod"),
            "--tag", "yaap-test", "--kernel-repo", "https://example.invalid/kernel.git",
            "--out", str(d / "incomplete.zip"),
        ], capture_output=True, text=True)
        assert incomplete.returncode != 0 and "YAAP provenance requires" in incomplete.stderr

        forced = d / "m-forced.zip"
        subprocess.run([sys.executable, str(ROOT / "tools/pack_module.py"),
                        "--ko-dir", str(d), "--insmod", str(d / "susfs_insmod"),
                        "--tag", "v0.0.0-test", "--kmi-override", "android15-6.6",
                        "--out", str(forced)], check=True)
        with zipfile.ZipFile(forced) as z:
            assert z.read("kmi_override").decode() == "android15-6.6\n"
            provenance = z.read("provenance.json").decode()
            assert '"kmi_override": "android15-6.6"' in provenance, provenance

        # The supported range is numeric: 5.4-6.6, not the 5.10-6.6 a text sort would give.
        older = d / "older"
        older.mkdir()
        for k in ("android11-5.4", "android12-5.10", "android15-6.6"):
            (older / f"susfs_guard_lkm-{k}.ko").write_bytes(b"mock")
        subprocess.run([sys.executable, str(ROOT / "tools/pack_module.py"),
                        "--ko-dir", str(older), "--insmod", str(d / "susfs_insmod"),
                        "--tag", "v0.0.0-test", "--out", str(d / "older.zip")], check=True)
        with zipfile.ZipFile(d / "older.zip") as z:
            assert "3 arm64 KMIs, 5.4-6.6" in z.read("module.prop").decode()

        # What the caller gets wrong has to fail loudly, not land in the ZIP.
        def run(ko_dir, tag="v0.0.0-test"):
            return subprocess.run([sys.executable, str(ROOT / "tools/pack_module.py"),
                                   "--ko-dir", str(ko_dir), "--insmod", str(d / "susfs_insmod"),
                                   "--tag", tag, "--out", str(d / "x.zip")],
                                  capture_output=True, text=True)

        r = run(d, tag="v1\nid=evil")
        assert r.returncode != 0 and "single line" in r.stderr, r.stderr
        bogus = d / "bogus"
        bogus.mkdir()
        (bogus / "susfs_guard_lkm-gki.ko").write_bytes(b"mock")
        r = run(bogus)
        assert r.returncode != 0 and "unexpected KMI name" in r.stderr, r.stderr
        print("pack test ok")


if __name__ == "__main__":
    main()
