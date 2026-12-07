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

log() { printf '\n==> %s\n' "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

# Labels go into res/values/strings.xml as text, so & < > must become entities.
# sed is used because in ${var//pat/repl} bash expands & in the replacement to
# the matched text, which turns "<" into "<lt;" instead of "&lt;".
xml_escape() {
  printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'
}

bootstrap() {
  mkdir -p "$TC"
  if [ ! -x "$JDK/bin/java" ]; then
    log "Downloading portable JDK 17"
    mkdir -p "$JDK"
    curl -fsSL -o "$TC/jdk.tgz" \
      "https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jdk/hotspot/normal/eclipse"
    tar xzf "$TC/jdk.tgz" -C "$JDK" --strip-components=1
    rm -f "$TC/jdk.tgz"
  fi
  export JAVA_HOME="$JDK"
  export PATH="$JDK/bin:$PATH"

  if [ ! -x "$BT/aapt2" ]; then
    log "Installing Android SDK build-tools 34 + platform 34"
    mkdir -p "$TC/clt" "$SDK"
    curl -fsSL -o "$TC/clt.zip" \
      "https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip"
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
  local ks="$TC/watchface.keystore"
  if [ ! -f "$ks" ]; then
    log "Creating a personal signing key at $ks"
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
  sed -i "s/__ACCENT__/$accent/g" "$work/res/raw/watchface.xml"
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
    --ks "$TC/watchface.keystore" --ks-key-alias watchface \
    --ks-pass pass:android --key-pass pass:android \
    --out "$DIST/naruto-$suffix.apk" "$work/aligned.apk"
}

validate() {
  local v="$TC/wff-validator.jar"
  if [ ! -f "$v" ]; then
    curl -fsSL -o "$v" \
      "https://github.com/google/watchface/releases/download/release/wff-validator.jar" \
      || { echo "    (validator unavailable, skipping schema check)"; return 0; }
  fi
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

# Faces are validated before anything is built, so one bad line names itself
# instead of surfacing later as a broken APK. CRLF is stripped so a checkout on
# Windows behaves the same as here.
mkdir -p "$OUT"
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