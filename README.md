# Naruto watch faces (personal use)

Resource-only Wear OS watch faces in the Watch Face Format (WFF v2), built for a
**Galaxy Watch5 Pro** (450×450, Wear OS 5 / API 34). No code, no permissions, no
network access — just resources the Wear OS platform renders.

Five faces, one APK each (Wear OS only shows one watch face per APK):

| APK | Watch face name | Package |
| --- | --- | --- |
| `dist/naruto-konoha.apk` | Konoha Orange | `com.personal.narutofaces.konoha` |
| `dist/naruto-chidori.apk` | Chidori | `com.personal.narutofaces.chidori` |
| `dist/naruto-sharingan.apk` | Sharingan | `com.personal.narutofaces.sharingan` |
| `dist/naruto-akatsuki.apk` | Akatsuki | `com.personal.narutofaces.akatsuki` |
| `dist/naruto-tsukuyomi.apk` | Tsukuyomi (Itachi) | `com.personal.narutofaces.tsukuyomi` |

Each face shows the character art, big digital time on a fixed 12-hour clock with
an AM/PM marker (`hourFormat="12"`; the marker is a separate `[AMPM_STRING]`
text because the time pattern has no AM/PM token), the date in the face's accent
colour, the current temperature in the bottom-left and today's step count in the
bottom-right. The temperature comes from the WFF v2 `[WEATHER.TEMPERATURE]`
data source and is only drawn when `[WEATHER.IS_AVAILABLE]` is true (it needs the
watch to know its location, usually via the paired phone), so it stays blank
rather than showing a fake 0. In ambient mode the art, weather and step line are
hidden and only the time/date are drawn, to keep the ambient frame mostly black.

Fan art, personal use only — do not publish these to Play, and the artwork is not
licensed from the rights holders.

## Install on the watch

1. **Enable debugging**: on the watch, Settings → About watch → Software → tap
   *Software version* 5 times. Then in Settings → Developer options enable
   *ADB debugging* and *Wireless debugging*, and **turn off “Turn off automatic
   Wi-Fi”** (otherwise the watch drops Wi-Fi — and the ADB connection — as soon as
   it reconnects to the phone by Bluetooth).
2. **Pair this computer with the watch — once.** On the watch: Settings →
   Developer options → Wireless debugging → *Pair new device*. It shows a Wi-Fi
   pairing code, an IP and a **pairing port**. Keep that screen open and run:

   ```bash
   adb pair <WATCH_IP>:<PAIRING_PORT>
   # then type the 6-digit code when prompted
   ```

   The pairing port is **not** the connection port. Without this step the watch
   rejects the connection and adb only says `failed to connect` (adb's log shows
   `SSLV3_ALERT_CERTIFICATE_UNKNOWN`).
3. **Connect.** The *Wireless debugging* screen shows a separate
   `IP address & port` for connecting; use that one:

   ```bash
   adb connect <WATCH_IP>:<CONNECTION_PORT>
   adb devices                            # should list the watch, not "offline"
   adb install -r dist/naruto-konoha.apk  # repeat for the others you want
   ```

   If the watch asks to allow debugging, accept it. Both ports change whenever
   wireless debugging is toggled or the watch reboots, and `adb connect` must be
   re-run after a Wi-Fi change or sleep.

   Once the watch is paired, adb discovers and connects to it by itself, so the
   manual `adb connect` above is only needed when `adb devices` is empty. Running
   it anyway lists the watch **twice** — the manual `IP:port` entry plus an
   auto-discovered `adb-...-_adb-tls-connect._tcp` one — and then `adb install`
   fails with `more than one device/emulator`. In that case drop the manual entry
   (`adb disconnect <WATCH_IP>:<CONNECTION_PORT>`) and keep the auto-discovered
   one, or name the target explicitly with `adb -s <WATCH_IP>:<CONNECTION_PORT>`.
4. On the watch: long-press the current watch face → swipe to the end → *Add watch
   face* → pick **Konoha Orange** / **Chidori** / **Sharingan** / **Akatsuki** /
   **Tsukuyomi**.

If a face does not appear, reboot the watch once and check that Wear OS is 5 or
newer (Settings → About watch → Software). These packages need API 34+.

If `adb connect` fails while `nc -vz <WATCH_IP> <PORT>` succeeds, the network is
fine and it is a pairing/trust problem: re-pair, and revoke old hosts on the watch
if the `~/.android/adbkey` was regenerated.

## Rebuild

```bash
./build.sh
```

The script downloads a portable JDK 17 and Android SDK build-tools into
`/tmp/watchface-toolchain` (override with `WATCHFACE_TOOLCHAIN`), wipes `build/`
and `dist/` so a face removed from `faces.txt` cannot keep shipping as an old APK,
validates every `watchface.xml` against the official WFF v2 schema, then writes
signed APKs to `dist/`. The schema check is mandatory: if the validator cannot be
downloaded the build stops, so point `WATCHFACE_VALIDATOR` at a local
`wff-validator.jar` to build offline. Signing uses a personal key in `.keystore/watchface.keystore` (password
`android`, git-ignored; override with `WATCHFACE_KEYSTORE`) — keep that file if you
want future builds to update the installed faces instead of conflicting. It lives
with the project rather than in `/tmp` so it survives a reboot; builds that find an
older key in the toolchain adopt it instead of replacing it. CI has no key checked
in, so its APKs are signed with a throwaway key and are meant as artifacts, not as
updates to a watch that already has these faces installed.

## Changing things

- **Add or swap a face**: drop a square image into `art/source/`, add a line to
  `faces.txt` (`id|package-suffix|label|#AARRGGBB accent|file.jpg`), rebuild.
- **Layout, fonts, what's shown**: `app/res/raw/watchface.xml`. It is a 450×450
  coordinate space; see the
  [WFF element reference](https://developer.android.com/reference/wear-os/wff/watch-face).
  Icons/hands would be extra drawables; `PartDraw` can draw shapes without images.
- **Bottom darkening / preview mock-up**: `tools/make_assets.py`.

The `.png` files under `build/` and `art/*-preview.png`, and the APKs under
`dist/`, are generated output; the previews are git-ignored and rebuilt each run.

## Edge tests

```bash
python3 tests/edge_cases.py
```

Builds 31 throwaway copies of the project with hostile input (missing art,
corrupt JPEGs, 1×1 and 4000 px images, CMYK, CRLF line endings, duplicate ids,
path escapes, XML-hostile labels, a deliberately broken watchface.xml) and
reports, per case, whether the build failed cleanly, silently accepted bad input,
or leaked a traceback. One case builds twice to prove the signing key is reused
rather than regenerated. Exits non-zero unless every case behaves.

## CI and merging

`.github/workflows/build.yml` builds all five faces and runs the edge suite on
every pull request into `main` (and on every push to `main`). `main` is protected:
changes land through a pull request, and the `Build and test` check must pass
before the merge button is enabled.