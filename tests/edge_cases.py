#!/usr/bin/env python3
"""Edge-case harness for the watch face build pipeline.

Each case builds a throwaway copy of the project with a hostile faces.txt or a
hostile image, runs build.sh, and records what actually happened:

  exit code   - did the build fail?
  apks        - how many APKs came out
  traceback   - did a Python traceback leak to the user?
  message     - the first useful error line

Expected outcome per case is either "ok" (a valid APK should be produced) or
"fail" (the build must stop with a readable error). A case passes only when the
exit status matches AND no traceback leaked. A case that "succeeds" while
producing a wrong or broken APK is reported as SILENT, not PASS.

Usage: python3 tests/edge_cases.py [--keep]
"""
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
WORK = Path("/tmp/wf-edge")
FIX = WORK / "fixtures"
TC = os.environ.get("WATCHFACE_TOOLCHAIN", "/tmp/watchface-toolchain")


def make_fixtures():
    FIX.mkdir(parents=True, exist_ok=True)
    base = Image.open(ROOT / "art/source/naruto.jpg").convert("RGB")

    def save(name, img, **kw):
        p = FIX / name
        img.save(p, **kw)
        return name

    save("ok.jpg", base.resize((1024, 1024)), quality=85)
    save("tiny.jpg", base.resize((1, 1)), quality=85)
    save("wide.jpg", base.resize((1600, 400)), quality=85)
    save("gray.png", base.convert("L").resize((450, 450)))
    save("cmyk.jpg", base.convert("CMYK").resize((450, 450)), quality=85)
    save("alpha.png", base.resize((450, 450)).convert("RGBA"))
    save("huge.jpg", base.resize((4000, 4000)), quality=80)
    (FIX / "corrupt.jpg").write_text("this is not a jpeg\n")
    (FIX / "empty.jpg").write_bytes(b"")


def run_case(case):
    d = WORK / "cases" / case["name"]
    shutil.rmtree(d, ignore_errors=True)
    (d / "art" / "source").mkdir(parents=True)
    for item in ("app", "tools"):
        shutil.copytree(ROOT / item, d / item)
    shutil.copy2(ROOT / "build.sh", d / "build.sh")

    # Optional sabotage of the copied project, e.g. a typo in watchface.xml.
    for rel, old, new in case.get("mutate", []):
        p = d / rel
        p.write_text(p.read_text().replace(old, new))

    for name in ("ok.jpg", "tiny.jpg", "wide.jpg", "gray.png", "cmyk.jpg",
                 "alpha.png", "corrupt.jpg", "empty.jpg", "huge.jpg"):
        if case.get("copy", True) and name != "huge.jpg":
            shutil.copy2(FIX / name, d / "art" / "source" / name)
    if "huge.jpg" in case.get("faces", ""):
        shutil.copy2(FIX / "huge.jpg", d / "art" / "source" / "huge.jpg")

    faces = case["faces"]
    if case.get("crlf"):
        (d / "faces.txt").write_bytes(faces.replace("\n", "\r\n").encode())
    else:
        (d / "faces.txt").write_text(faces)

    if case.get("sentinel"):
        (d / "keep").mkdir()
        (d / "keep" / "sentinel.txt").write_text("do not delete\n")

    tc = case.get("toolchain", TC)
    start = time.time()
    try:
        p = subprocess.run(["bash", "build.sh"], cwd=d, capture_output=True,
                           text=True, timeout=300,
                           env={**os.environ, "WATCHFACE_TOOLCHAIN": tc})
        rc, out = p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        rc, out = "TIMEOUT", ""
    elapsed = time.time() - start

    apks = sorted(x.name for x in (d / "dist").glob("*.apk")) if (d / "dist").exists() else []
    traceback_leak = "Traceback (most recent call last)" in out
    msg = ""
    for line in reversed(out.splitlines()):
        s = line.strip()
        if not s or s.startswith("+") or s.startswith("=="):
            continue
        if any(k in s for k in ("ERROR", "error:", "Error", "Traceback", "missing",
                                "invalid", "not well-formed", "failed", "FAILED")):
            msg = s[:110]
            break

    expect = case["expect"]
    want_apks = case.get("want_apks", 1)
    problems = []
    if expect == "ok":
        if rc != 0:
            problems.append("build failed")
        elif len(apks) != want_apks:
            problems.append(f"{len(apks)} APKs, wanted {want_apks}")
    else:
        if rc == 0:
            problems.append("accepted bad input")
    if traceback_leak:
        problems.append("traceback leaked")
    for needle in case.get("must_match", []):
        if needle not in out:
            problems.append(f"output never said {needle!r}")
    for rel, needle in case.get("file_contains", []):
        fp = d / rel
        if not fp.exists() or needle not in fp.read_text():
            problems.append(f"{rel} missing {needle!r}")

    if not problems:
        verdict = "PASS"
    elif expect == "ok" and rc == 0 and not traceback_leak:
        verdict = "SILENT"
    else:
        verdict = "FAIL"

    if case.get("sentinel"):
        kept = (d / "keep" / "sentinel.txt").exists()
        if not kept:
            verdict = "FAIL"
            problems.append("deleted a sibling folder")

    return dict(name=case["name"], expect=expect, rc=rc, apks=len(apks),
                tb="yes" if traceback_leak else "no", verdict=verdict,
                msg="; ".join(problems) or msg, secs=elapsed)


CASES = [
    # --- happy paths -------------------------------------------------------
    dict(name="01_baseline", expect="ok",
         faces="naruto|konoha|Konoha Orange|#FFFF7A18|ok.jpg\n"),
    dict(name="02_two_faces", expect="ok", want_apks=2,
         faces="naruto|konoha|Konoha Orange|#FFFF7A18|ok.jpg\n"
               "sasuke|chidori|Chidori|#FF7C4DFF|ok.jpg\n"),
    dict(name="03_unicode_label", expect="ok",
         faces="naruto|konoha|ナルト|#FFFF7A18|ok.jpg\n"),
    dict(name="04_long_label", expect="ok",
         faces="naruto|konoha|" + "A" * 120 + "|#FFFF7A18|ok.jpg\n"),
    dict(name="05_lowercase_hex", expect="ok",
         faces="naruto|konoha|Konoha Orange|#ffff7a18|ok.jpg\n"),
    dict(name="06_tiny_image_1x1", expect="ok",
         faces="naruto|konoha|Konoha|#FFFF7A18|tiny.jpg\n"),
    dict(name="07_wide_image", expect="ok",
         faces="naruto|konoha|Konoha|#FFFF7A18|wide.jpg\n"),
    dict(name="08_grayscale", expect="ok",
         faces="naruto|konoha|Konoha|#FFFF7A18|gray.png\n"),
    dict(name="09_cmyk", expect="ok",
         faces="naruto|konoha|Konoha|#FFFF7A18|cmyk.jpg\n"),
    dict(name="10_transparent_png", expect="ok",
         faces="naruto|konoha|Konoha|#FFFF7A18|alpha.png\n"),
    dict(name="11_huge_4000px", expect="ok",
         faces="naruto|konoha|Konoha|#FFFF7A18|huge.jpg\n"),

    # --- bad input: must stop with a readable error ------------------------
    dict(name="12_short_accent", expect="fail",
         faces="naruto|konoha|Konoha|#FF7A1|ok.jpg\n"),
    dict(name="13_no_hash_accent", expect="fail",
         faces="naruto|konoha|Konoha|FF7A18|ok.jpg\n"),
    # Labels are text inside strings.xml: & < > must be escaped, not rejected.
    dict(name="14_amp_in_label", expect="ok",
         faces="naruto|konoha|Pain & Itachi|#FFFF7A18|ok.jpg\n",
         file_contains=[("build/naruto/res/values/strings.xml", "Pain &amp; Itachi")]),
    dict(name="15_angle_in_label", expect="ok",
         faces="naruto|konoha|A < B > C|#FFFF7A18|ok.jpg\n",
         file_contains=[("build/naruto/res/values/strings.xml", "A &lt; B &gt; C")]),
    dict(name="30_quotes_in_label", expect="ok",
         faces='naruto|konoha|Itachi "Crow" Kage|#FFFF7A18|ok.jpg\n',
         file_contains=[("build/naruto/res/values/strings.xml", 'Itachi "Crow" Kage')]),
    dict(name="16_missing_art", expect="fail",
         faces="naruto|konoha|Konoha|#FFFF7A18|nope.jpg\n"),
    dict(name="17_corrupt_art", expect="fail",
         faces="naruto|konoha|Konoha|#FFFF7A18|corrupt.jpg\n"),
    dict(name="18_empty_art_file", expect="fail",
         faces="naruto|konoha|Konoha|#FFFF7A18|empty.jpg\n"),
    dict(name="19_empty_faces", expect="fail", faces=""),
    dict(name="20_comments_only", expect="fail",
         faces="# nothing here\n# still nothing\n"),
    # A Windows checkout has CRLF; the art path must not carry the \r along.
    dict(name="21_crlf_line_endings", expect="ok", crlf=True,
         faces="naruto|konoha|Konoha|#FFFF7A18|ok.jpg\n"),
    dict(name="22_extra_field", expect="fail",
         faces="naruto|konoha|Konoha|#FFFF7A18|ok.jpg|extra\n"),
    dict(name="23_spaces_in_fields", expect="fail",
         faces="naruto | konoha | Konoha | #FFFF7A18 | ok.jpg\n"),

    # --- duplicate keys: a face must not vanish silently -------------------
    dict(name="24_duplicate_suffix", expect="fail", want_apks=2,
         faces="naruto|konoha|Konoha|#FFFF7A18|ok.jpg\n"
               "sasuke|konoha|Chidori|#FF7C4DFF|ok.jpg\n"),
    dict(name="25_duplicate_id", expect="fail", want_apks=2,
         faces="naruto|konoha|Konoha|#FFFF7A18|ok.jpg\n"
               "naruto|chidori|Chidori|#FF7C4DFF|ok.jpg\n"),

    # --- path escape: must not touch anything outside build/ ---------------
    dict(name="26_id_path_escape", expect="fail", sentinel=True,
         faces="../keep|konoha|Konoha|#FFFF7A18|ok.jpg\n"),

    # --- the schema check must actually fail on a broken face ---------------
    dict(name="28_broken_watchface_xml", expect="fail",
         faces="naruto|konoha|Konoha|#FFFF7A18|ok.jpg\n",
         mutate=[("app/res/raw/watchface.xml", "PartImage", "PartDrw")],
         must_match=["NOT valid"]),
    dict(name="29_broken_xml_in_second_face", expect="fail",
         faces="naruto|konoha|Konoha|#FFFF7A18|ok.jpg\n"
               "sasuke|chidori|Chidori|#FF7C4DFF|ok.jpg\n",
         mutate=[("app/res/raw/watchface.xml", "<DigitalClock", "<DigitalClok")],
         must_match=["NOT valid"]),

    # --- lost signing key: build should still work ------------------------
    dict(name="27_fresh_keystore", expect="ok",
         faces="naruto|konoha|Konoha|#FFFF7A18|ok.jpg\n",
         toolchain="/tmp/wf-edge/tc-fresh"),
]


def run_keystore_reuse():
    """Build twice in one copy: the second run must sign with the same key.

    A changed certificate would make ``adb install -r`` of a rebuilt face fail
    on a watch that already has it, so losing/replacing the key is a real bug.
    """
    name = "31_keystore_reused"
    d = WORK / "cases" / name
    shutil.rmtree(d, ignore_errors=True)
    (d / "art" / "source").mkdir(parents=True)
    for item in ("app", "tools"):
        shutil.copytree(ROOT / item, d / item)
    shutil.copy2(ROOT / "build.sh", d / "build.sh")
    shutil.copy2(FIX / "ok.jpg", d / "art" / "source" / "ok.jpg")
    (d / "faces.txt").write_text("naruto|konoha|Konoha Orange|#FFFF7A18|ok.jpg\n")

    ks = d / ".keystore" / "watchface.keystore"
    env = {**os.environ, "WATCHFACE_TOOLCHAIN": TC}
    digests, out, problems = [], "", []
    start = time.time()
    for attempt in (1, 2):
        p = subprocess.run(["bash", "build.sh"], cwd=d, capture_output=True,
                           text=True, timeout=300, env=env)
        out += p.stdout + p.stderr
        if p.returncode != 0:
            problems.append(f"build {attempt} failed")
            break
        if not ks.exists():
            problems.append(f"build {attempt} left no keystore")
            break
        digests.append(hashlib.sha256(ks.read_bytes()).hexdigest())

    if len(digests) == 2 and digests[0] != digests[1]:
        problems.append("second build replaced the signing key")

    return dict(name=name, expect="ok", rc=0 if not problems else 1,
                apks=1 if not problems else 0,
                tb="yes" if "Traceback (most recent call last)" in out else "no",
                verdict="PASS" if not problems else "FAIL",
                msg="; ".join(problems), secs=time.time() - start)


def prepare_fresh_toolchain():
    """A toolchain dir with everything except the keystore, to test key creation."""
    fresh = Path("/tmp/wf-edge/tc-fresh")
    if fresh.exists():
        return
    fresh.mkdir(parents=True)
    for name in ("jdk", "sdk", "fonts"):
        src = Path(TC) / name
        if src.exists():
            os.symlink(src, fresh / name)
    jar = Path(TC) / "wff-validator.jar"
    if jar.exists():
        shutil.copy2(jar, fresh / "wff-validator.jar")


def main():
    keep = "--keep" in sys.argv
    WORK.mkdir(parents=True, exist_ok=True)
    make_fixtures()
    prepare_fresh_toolchain()

    results = []
    for case in CASES:
        sys.stdout.write(f"  running {case['name']} ...\n")
        sys.stdout.flush()
        results.append(run_case(case))

    sys.stdout.write("  running 31_keystore_reused ...\n")
    sys.stdout.flush()
    results.append(run_keystore_reuse())

    print()
    print(f"{'case':<24}{'expect':<8}{'rc':<8}{'apks':<6}{'tb':<5}{'verdict':<9}note")
    print("-" * 108)
    for r in results:
        print(f"{r['name']:<24}{r['expect']:<8}{str(r['rc']):<8}{r['apks']:<6}"
              f"{r['tb']:<5}{r['verdict']:<9}{r['msg']}")
    print("-" * 108)
    counts = {}
    for r in results:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1
    print("summary: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))

    if not keep:
        shutil.rmtree(WORK / "cases", ignore_errors=True)
    return 0 if counts.get("FAIL", 0) == 0 and counts.get("SILENT", 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
