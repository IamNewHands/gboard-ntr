# Gboard-NTR (iOS Gboard enhancement patch)

[中文](README.md) | **English**

A no-source reverse-engineering patch for the official **iOS Gboard 2.3.19**: an Objective-C dylib (`libgkx.dylib`) is injected into the stock app, combined with lossless binary rewriting.

> **Design philosophy: stay native.** The stock Google Mozc Pinyin engine, the original key layouts and Glide Typing are kept intact. No added keyboard height, no view occlusion, no touch interception.

---

## What it does

**1. Bundled Rime "Wanxiang" dictionary**
60,000 curated entries, slimmed down to a 1.61 MB file. Copied into the App Group container on first launch, so it works out of the box without inflating the install size.

**2. Nine-key action key: retype / dismiss / newline**
Only the native emoji key on the nine-key layout and its symbol pages is replaced; the 26-key layout and the return key stay untouched. It shows **重输 (retype)** while composing, **收起 (dismiss)** when there are suggestions but no composition, and **换行 (newline)** when idle. Native background and colours are preserved, with no added height or occlusion, and switching pages no longer flashes the native emoji.

**3. G-logo page trimming**
The YouTube, Contacts, GIF and Sticker pages are removed, leaving emoji, kaomoji and the built-in pages. Any class missing from a future Gboard build is skipped.

**4. Phrases**
A "常用语" page is added to the G-logo picker and follows the keyboard skin. With pinning off, tapping a phrase inserts it and closes the panel; with pinning on, the panel stays open. It can be edited inside the keyboard, and Settings → Gboard → Phrases in the main app is a second entry point.

**5. Punctuation long-press popup**
Holding the punctuation key on either the nine-key pinyin or 123 page for 0.32 s shows a row of symbols; slide to one and release to insert it. Each page has its own editable symbol list and count (1–10), and the colours follow the keyboard skin. The digit key is located by its native `softkey_9keys_punctuation_candidates` definition. Its gesture is attached to the native digit collection that receives touches and accepts only starts inside the punctuation cell, leaving normal digit taps unchanged. Because both pages share that key definition, settings are selected by the actual loaded layout, not by the definition.

The 123 page stays open after typing until you switch pages yourself. The separate symbol page keeps single-tap return to pinyin, double-tap locking, and paired-symbol completion.

**6. Diagnostic log (off by default)**
Nothing is recorded by default. The switch lives in Settings → Gboard → Diagnostic log and takes effect across processes within half a second.

**7. "中/英" label on the language key**
The language key (3rd key of the nine-key left column and the top-right key of the 26-key layout) ships with a globe icon only; it now shows 中 and 英, the current language fully opaque and the other dimmed. The overlay is purely visual — touches and language switching stay on the native path — and switching language or pages no longer flashes the globe.

**8. Nine-key left column order**
Top to bottom: 123 / pinyin / language / symbols. The original build has the language key fourth and symbols third, so the injection swaps the two restoration identifiers; the Auto Layout chain is untouched, which means no extra constraints and no flicker when switching pages.

---

## Development red lines

1. **Never touch the keyboard root constraints or height** — candidates get pushed off-screen or gaps appear.
2. **Never intercept key touch events** — Glide Typing is sensitive to touch continuity; only an independent subview on the target key is allowed.
3. **Dictionary limits are hard** — at most 70,000 entries and 2.5 MB, with redundant fields omitted, or Jetsam kills the extension.
4. **Windows packaging must preserve Unix modes** — 0o755 for executables, 0o644 for data files, or signing fails or the extension is killed.
5. **Lossless injection** — write `LC_LOAD_DYLIB` only into the zero padding after the load commands; rewrite App Groups at equal length.

---

## Repository layout

```
gboard-ntr/
├── dylib/                     # injected source (gkx.m and headers)
├── tools/
│   ├── inject.py              # Mach-O injection + App Group rewrite + Unix modes
│   ├── dict_converter.py      # Wanxiang dictionary → compact Protobuf
│   ├── inspect_signed.py      # read-only Mach-O / permission self-check
│   ├── swap_dylib.py          # replace libgkx.dylib inside a packed IPA (CI)
│   ├── verify_release_package.py # read-only: only the dylib changed, and it matches CI
│   └── publish_release.py     # publish to GitHub Release
├── tests/                     # source-level contract tests
├── .github/workflows/         # CI: build dylib → swap → publish
├── dist/                      # build output
├── README.md / README.en.md
└── agent.md                   # reverse-engineering notes and pitfalls
```

---

## Build and publish

**CI does everything (normal path)**: push a change under `dylib/`. CI compiles the new `libgkx.dylib`, takes the previous release's IPA as the base package, swaps the dylib inside it, then **publishes a new release**: new tag, version in the asset name, and the old release left untouched so a broken build can be rolled back by reinstalling the previous one.

**Shipping the next version**: edit `RELEASE_VERSION` (the version being published) and `BASE_VERSION` (the release used as the base package) at the top of `.github/workflows/build-dylib.yml`, and add `docs/aegis/work/2026-12-10-perf-review/release-body-<version>.md` as the release body. Size and SHA-256 can be placeholders — CI fills them in from the remote digests.

**Local packaging** (when the dictionary or injection logic changed):

```powershell
# 1. Convert the dictionary (optional)
python tools/dict_converter.py --dir "%APPDATA%\Rime\dicts" -o "dist/user_dictionary.db" --max 60000

# 2. Inject and repack (--app-group is optional)
python tools/inject.py --ipa "../ipa/Gboard_2.3.19.ipa" --dylib "dist/libgkx.dylib" `
  --dict "dist/user_dictionary.db" `
  --out "dist/gboard-ntr-1.4-unsigned.ipa"

# 3. Publish (--version sets the new tag and asset name; --in-place overwrites an old release)
python tools/publish_release.py --asset dist/gboard-ntr-1.4-unsigned.ipa --version 1.4 --refresh-sha
```

**The App Group is resolved at runtime, so you do not re-package per signer.** On launch `libgkx.dylib` reads `com.apple.security.application-groups` from its own code signature, picks the first group whose container actually resolves, and redirects every `group.*` lookup there — including the strings hard-coded in Gboard's own binary. The same unsigned IPA therefore works when re-signed with anyone's certificate.

`--app-group` is now optional: **omit it to leave the packaged strings untouched** and let runtime resolution handle it. Pass it only when you deliberately want to pin the in-package string to one fixed group (then `inject.py` rewrites the native Mach-O strings in place).

Download URLs are pinned per tag instead of drifting with `latest`:
```
https://github.com/IamNewHands/gboard-ntr/releases/download/v1.4/gboard-ntr-1.4-unsigned.ipa
```
To roll back, use the previous release's tag and version, e.g. `.../download/v1.0/gboard-ntr-1.0-unsigned.ipa`.

---

## Install

1. Self-sign with **LCSign**, SideStore, TrollStore or similar and install. Your own certificate is enough — no repackaging needed.
2. Enable **Allow Full Access** in Settings → General → Keyboard → Keyboards → Gboard (the dictionary and configuration depend on the App Group).
3. If nothing changed after an overwrite install, remove the keyboard and add it again, or restart the host app.

> The signer must entitle the app with **at least one** App Group (free Apple IDs support the App Groups capability). With no group at all, the dylib can only fall back to the packaged default `group.zunbengege.top`, which still fails under certificate signing — TrollStore is exempt.

---

## ⚠️ Disclaimer and license

* This repository contains **no** Google binary and no IPA — only injection source, dictionary tooling and documentation. You must obtain a genuine **Gboard 2.3.19** IPA yourself.
* Patched builds are for **personal, self-signed testing only**. Do not redistribute or use commercially. Gboard and Mozc remain the property of Google.
* Provisioning profiles and certificates are your responsibility; `group.zunbengege.top` is only the fallback placeholder — the effective group comes from your signature.
* The patch performs unsigned binary injection; behaviour may change after a system or signing-tool update. Use at your own risk.
