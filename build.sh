#!/usr/bin/env bash
# Builds one sideloadable watch face APK per line in faces.txt.
#
# Target: Wear OS 5+ (API 34), Watch Face Format v2 — e.g. Galaxy Watch 5/5 Pro,
# Pixel Watch, TicWatch. The 450x450 canvas matches the Watch5 Pro's 450x450 screen
# exactly (WFF scales it on other devices).
#
# Uses a self-contained toolchain (portable JDK + Android SDK build-tools) under
# $WATCHFACE_TOOLCHAIN (default /tmp/watchface-toolchain) so nothing large lands in
# the repo. Re-running reuses whatever is already downloaded.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TC="${WATCHFACE_TOOLCHAIN:-/tmp/watchface-toolchain}"
JDK="$TC/jdk"
SDK="$TC/sdk"
BT="$SDK/build-tools/34.0.0"
JAR="$SDK/platforms/android-34/android.jar"
FONTS="$TC/fonts"
OUT="$ROOT/build"
DIST="$ROOT/dist"
ART="$ROOT/art/source"
# The signing key lives with the project (git-ignored), not in the throwaway
# toolchain: macOS can clear /tmp, and losing the key means installed faces can
# no longer be updated in place.
KEYSTORE="${WATCHFACE_KEYSTORE:-$ROOT/.keystore/watchface.keystore}"
# Official WFF v2 schema validator. Point WATCHFACE_VALIDATOR at a local copy to
# skip the download; there is no way to skip validation silently.
VALIDATOR="${WATCHFACE_VALIDATOR:-$TC/wff-validator.jar}"

log() { printf '\n==> %s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

# The portable toolchain is downloaded per host OS. CI runs Linux x64; a Mac
# checkout uses the mac builds so the same script works on both.
case "$(uname -s)" in
  Darwin)
    JDK_OS=mac
    case "$(uname -m)" in
      arm64) JDK_ARCH=aarch64 ;;
      *)     JDK_ARCH=x64 ;;
    esac
    CLT_ZIP=commandlinetools-mac-11076708_latest.zip
    ;;
  Linux)
    JDK_OS=linux
    JDK_ARCH=x64
    CLT_ZIP=commandlinetools-linux-11076708_latest.zip
    ;;
  *) die "unsupported operating system: $(uname -s)" ;;
esac

# Labels go into res/values/strings.xml as text, so & < > must become entities.
# sed is used because in ${var//pat/repl} bash expands & in the replacement to
# the matched text, which turns "<" into "<lt;" instead of "&lt;".
xml_escape() {
  printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'
}

bootstrap() {
  mkdir -p "$TC"
  # macOS JDK archives keep the runtime under Contents/Home. Flatten it so the
  # rest of this script can assume $JDK/bin/java on every platform.
  if [ -d "$JDK/Contents/Home" ] && [ ! -x "$JDK/bin/java" ]; then
    mv "$JDK/Contents/Home"/* "$JDK"/
    [ -x "$JDK/bin/java" ] && rm -rf "$JDK/Contents"
  fi
  if [ ! -x "$JDK/bin/java" ]; then
    log "Downloading portable JDK 17"
    mkdir -p "$JDK"
    curl -fsSL -o "$TC/jdk.tgz" \
      "https://api.adoptium.net/v3/binary/latest/17/ga/$JDK_OS/$JDK_ARCH/jdk/hotspot/normal/eclipse"
    tar xzf "$TC/jdk.tgz" -C "$JDK" --strip-components=1
    rm -f "$TC/jdk.tgz"
  fi
  export JAVA_HOME="$JDK"
  export PATH="$JDK/bin:$PATH"

  if [ ! -x "$BT/aapt2" ]; then
    log "Installing Android SDK build-tools 34 + platform 34"
    mkdir -p "$TC/clt" "$SDK"
    curl -fsSL -o "$TC/clt.zip" \
      "https://dl.google.com/android/repository/$CLT_ZIP"
    unzip -q -o "$TC/clt.zip" -d "$TC/clt"
    rm -f "$TC/clt.zip"
    ( yes | "$TC/clt/cmdline-tools/bin/sdkmanager" --sdk_root="$SDK" --licenses >/dev/null 2>&1 ) || true
    "$TC/clt/cmdline-tools/bin/sdkmanager" --sdk_root="$SDK" \
      "build-tools;34.0.0" "platforms;android-34" >/dev/null
  fi
  [ -f "$JAR" ] || die "missing $JAR"

  if ! ls "$FONTS"/*.ttf >/dev/null 2>&1; then
    log "Fetching fonts for the preview mock-ups"
    mkdir -p "$FONTS"
    local base="https://raw.githubusercontent.com/googlefonts/roboto-2/main/src/hinted"
    curl -fsSL -o "$FONTS/Roboto-Bold.ttf" "$base/Roboto-Bold.ttf" \
      && curl -fsSL -o "$FONTS/Roboto-Regular.ttf" "$base/Roboto-Regular.ttf" \
      || echo "    (font download failed; previews will use a fallback font)"
  fi
}

ensure_keystore() {
  local ks="$KEYSTORE"
  # Older builds generated the key inside the toolchain. Adopt it once instead of
  # generating a new one, otherwise the rebuilt APKs would carry a different
  # certificate and refuse to update the faces already on the watch.
  if [ ! -f "$ks" ] && [ -f "$TC/watchface.keystore" ]; then
    mkdir -p "$(dirname "$ks")"
    cp "$TC/watchface.keystore" "$ks"
    log "Adopted the existing signing key from $TC/watchface.keystore"
  fi
  if [ ! -f "$ks" ]; then
    log "Creating a personal signing key at $ks"
    mkdir -p "$(dirname "$ks")"
    keytool -genkeypair -keystore "$ks" -alias watchface -keyalg RSA -keysize 2048 \
      -validity 10000 -storepass android -keypass android \
      -dname "CN=Naruto Watch Face, OU=Personal, O=Personal, C=US" >/dev/null
  fi
}

build_face() {
  local id="$1" suffix="$2" label="$3" accent="$4" src="$5"
  local work="$OUT/$id"
  local pkg="com.personal.narutofaces.$suffix"
  local label_xml
  label_xml=$(xml_escape "$label")

  log "Building $label ($pkg)"
  rm -rf "$work"
  mkdir -p "$work"
  cp -r "$ROOT/app/res" "$work/res"
  mkdir -p "$work/res/values"

  cat > "$work/res/values/strings.xml" <<EOF
<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="watch_face_name">$label_xml</string>
</resources>
EOF
  # GNU sed and BSD sed (macOS) disagree about -i, so write through a temp file.
  sed "s/__ACCENT__/$accent/g" "$work/res/raw/watchface.xml" > "$work/watchface.xml.tmp"
  mv "$work/watchface.xml.tmp" "$work/res/raw/watchface.xml"
  WATCHFACE_FONT_DIR="$FONTS" python3 "$ROOT/tools/make_assets.py" \
    "$ART/$src" "$work/res" "$accent" "$id" "$label" "$ROOT/art"

  sed "s/__PACKAGE__/$pkg/" "$ROOT/app/AndroidManifest.xml" > "$work/AndroidManifest.xml"

  # Compile + link resources. Resource-only, so there is no javac/d8 step at all.
  "$BT/aapt2" compile --dir "$work/res" -o "$work/compiled.zip" >/dev/null
  "$BT/aapt2" link \
    -o "$work/unsigned.apk" \
    -I "$JAR" \
    --manifest "$work/AndroidManifest.xml" \
    --min-sdk-version 34 \
    --target-sdk-version 34 \
    --version-code 1 \
    --version-name 1.0 \
    "$work/compiled.zip"

  "$BT/zipalign" -f -p 4 "$work/unsigned.apk" "$work/aligned.apk"
  mkdir -p "$DIST"
  "$BT/apksigner" sign \
    --ks "$KEYSTORE" --ks-key-alias watchface \
    --ks-pass pass:android --key-pass pass:android \
    --out "$DIST/naruto-$suffix.apk" "$work/aligned.apk"
}

validate() {
  local v="$VALIDATOR"
  if [ ! -f "$v" ]; then
    log "Downloading the WFF v2 schema validator"
    mkdir -p "$(dirname "$v")"
    # Never continue without the check: APKs that only look fine are worse than
    # a stopped build, so a failed download is an error, not a warning.
    curl -fsSL -o "$v" \
      "https://github.com/google/watchface/releases/download/release/wff-validator.jar" \
      || { rm -f "$v"; die "could not download the WFF v2 validator (put a local copy at $v or set WATCHFACE_VALIDATOR)"; }
  fi
  [ -f "$v" ] || die "validator missing: $v"
  log "Validating built watch face XML against the WFF v2 schema"
  # The validator exits 0 even for an invalid file and reports failure as
  # "... is NOT valid ...", so the exit code is useless and matching the word
  # "valid" matches the failure line too. Match the failure text explicitly.
  local f face out found=0
  for f in "$OUT"/*/res/raw/watchface.xml; do
    [ -f "$f" ] || continue
    found=1
    face="${f#"$OUT"/}"; face="${face%%/*}"
    out="$OUT/$face/validation.log"
    if java -jar "$v" 2 "$f" > "$out" 2>&1 && ! grep -q 'NOT valid' "$out"; then
      printf '    %s: valid\n' "$face"
      rm -f "$out"
    else
      printf '    %s: INVALID (%s)\n' "$face" "$f"
      tail -6 "$out"
      exit 1
    fi
  done
  [ "$found" = 1 ] || die "no watch face XML was built (check faces.txt)"
}

bootstrap
ensure_keystore

# Start from empty output dirs. Without this a face deleted from faces.txt keeps
# shipping from dist/ (and stale APKs get installed on the watch), and a removed
# package lingers in build/ for the validator to check.
rm -rf "$OUT" "$DIST"
mkdir -p "$OUT"

# Faces are validated before anything is built, so one bad line names itself
# instead of surfacing later as a broken APK. CRLF is stripped so a checkout on
# Windows behaves the same as here.
FACES_NORM="$OUT/faces.txt"
tr -d '\r' < "$ROOT/faces.txt" > "$FACES_NORM"

seen_ids=" "
seen_suffixes=" "
lineno=0
while IFS='|' read -r id suffix label accent src || [ -n "$id" ]; do
  lineno=$((lineno + 1))
  case "$id" in ''|'#'*) continue ;; esac
  where="faces.txt line $lineno"

  [[ "$id" =~ ^[a-z0-9-]+$ ]] \
    || die "$where: bad face id '$id' (lowercase letters, digits and dashes only)"
  [[ "$suffix" =~ ^[a-z0-9]+$ ]] \
    || die "$where: bad package suffix '$suffix' (lowercase letters and digits only)"
  [[ "$accent" =~ ^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$ ]] \
    || die "$where: bad accent colour '$accent' (expected #RRGGBB or #AARRGGBB)"
  case "$seen_ids" in *" $id "*) die "$where: duplicate face id '$id'" ;; esac
  case "$seen_suffixes" in *" $suffix "*)
    die "$where: duplicate package suffix '$suffix' (both faces would ship the same APK)" ;;
  esac
  seen_ids="$seen_ids$id "
  seen_suffixes="$seen_suffixes$suffix "

  [ -f "$ART/$src" ] || die "$where: missing art: $ART/$src"
  build_face "$id" "$suffix" "$label" "$accent" "$src"
done < "$FACES_NORM"

validate

log "APKs in dist/"
ls -lh "$DIST"/*.apk