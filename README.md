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
colour, and today's step count. In ambient
mode the art and step line are hidden and only the time/date are drawn, to keep the
ambient frame mostly black.

Fan art, personal use only — do not publish these to Play, and the artwork is not
licensed from the rights holders.

## Install on the watch

1. **Enable debugging**: on the watch, Settings → About watch → Software → tap
   *Software version* 5 times. Then Settings → Developer options → enable
   *ADB debugging* and *Debug over Wi-Fi*.
2. **Put the watch and computer on the same Wi-Fi.** The watch's Developer options
   screen shows an IP address and port.
3. From a computer with `adb` (Android platform-tools):

   ```bash
   adb connect <WATCH_IP>:<PORT>          # e.g. adb connect 192.168.1.42:5555
   adb install -r naruto-konoha.apk       # repeat for the others you want
   ```

   If the watch asks to allow debugging, accept it.
4. On the watch: long-press the current watch face → swipe to the end → *Add watch
   face* → pick **Konoha Orange** / **Chidori** / **Sharingan** / **Akatsuki** /
   **Tsukuyomi**.

If a face does not appear, reboot the watch once and check that Wear OS is 5 or
newer (Settings → About watch → Software). These packages need API 34+.

## Rebuild

```bash
./build.sh
```

The script downloads a portable JDK 17 and Android SDK build-tools into
`/tmp/watchface-toolchain` (override with `WATCHFACE_TOOLCHAIN`), validates every
`watchface.xml` against the official WFF v2 schema, then writes signed APKs to
`dist/`. Signing uses a personal key saved as
`/tmp/watchface-toolchain/watchface.keystore` (password `android`) — keep that file
if you want future builds to update the installed faces instead of conflicting.

## Changing things

- **Add or swap a face**: drop a square image into `art/source/`, add a line to
  `faces.txt` (`id|package-suffix|label|#AARRGGBB accent|file.jpg`), rebuild.
- **Layout, fonts, what's shown**: `app/res/raw/watchface.xml`. It is a 450×450
  coordinate space; see the
  [WFF element reference](https://developer.android.com/reference/wear-os/wff/watch-face).
  Icons/hands would be extra drawables; `PartDraw` can draw shapes without images.
- **Bottom darkening / preview mock-up**: `tools/make_assets.py`.

The `.png` files under `build/` and the APKs under `dist/` are generated output.

## Edge tests

```bash
python3 tests/edge_cases.py
```

Builds 30 throwaway copies of the project with hostile input (missing art,
corrupt JPEGs, 1×1 and 4000 px images, CMYK, CRLF line endings, duplicate ids,
path escapes, XML-hostile labels, a deliberately broken watchface.xml) and
reports, per case, whether the build failed cleanly, silently accepted bad input,
or leaked a traceback. Exits non-zero unless every case behaves.