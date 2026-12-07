# CGS Polyglot

Source code for an independent City Game Studio mod translation prototype.
Original code and terminology are licensed under the MIT license.

## Status

**This is a source review snapshot, not a supported Workshop release.**
City Game Studio Workshop items are data-only JSON. The game developer has
confirmed that there is no supported Workshop script startup hook, that one is
not planned, and that the `override.cfg` route used by this prototype is not
supported. Publishing this code does not imply approval or collaboration.

The repository preserves two different implementations:

- `polyglot.py`: an author-side English-to-Russian dictionary generator. Its
  output uses the normal `translation.add` JSON format. Generated translations
  need review before publication and cover the texts present when generated.
- `integration/`: an experimental in-game interface, installer and translation
  worker. It requires a local autoload installation and cannot be made to run
  merely by subscribing to its JSON marker in Workshop.

No game files, fonts, subscribed mods, executables, model weights, email
correspondence or personal logs are included. Development used AI assistance.

## Code map

- `polyglot.py`: JSON parsing, localized-field extraction, formatting protection,
  fingerprinting, OPUS-MT inference and dictionary generation.
- `integration/worker.py`: job processing, per-language caches, cancellation,
  offline inference and the optional MyMemory online provider.
- `integration/multilingual.py`: M2M100 CPU inference.
- `integration/cgs_polyglot.gd`: experimental Godot 2.1 interface and runtime
  application/removal of translations. It uses existing game resources.
- `integration/installer.py`: historical one-time local autoload installation,
  with ownership checks and preservation of edited files during uninstall.
- `integration/ui_locales.json`: interface translations for 17 game languages.
- `tools/`: pinned model preparation and Windows build tools.

## Coverage and limitations

The runtime prototype translates supported **English source text** into the
17 language choices exposed by the game. This does not mean arbitrary source
languages or every field of every mod are supported. Images, Steam page text
and strings without a resolvable English source are outside its scope.

Supported fields include translation dictionaries, technology names, events,
store features, themes, difficulty/speed/map labels and review strings. Company,
platform, game and person names are protected. Existing author translations
are kept, except technology entries covered by reviewed terminology. Conflicting
keys are reported rather than guessed. Machine translation quality varies.

The Godot interface follows the game's language independently of the chosen
mod translation language. Portuguese and Brazilian Portuguese share an offline
Portuguese model, so regional distinctions are not guaranteed.

The experimental interface depends on internal scene paths and can break after
game updates. The source includes fixes made after the local 0.3.1 packages;
those old packages have not been rebuilt or published with these changes.

## Data flow

Offline inference runs locally using OPUS-MT en-ru and M2M100 converted to
CTranslate2 INT8. No network requests are needed during offline translation.
Building models requires downloading their pinned upstream files separately.

The experimental interface reads the enabled mod list. If that list cannot
be read, it submits an empty list instead of translating all subscriptions.
Original mod JSON, game EXE/PCK files and saves are not edited by translation.

Selecting Online sends extracted text to the fixed HTTPS MyMemory endpoint.
There are no bundled credentials, quota workarounds or telemetry service.
The provider sees the request IP and receives the submitted text. Its own
availability, storage terms and quotas apply. Local jobs and caches may contain
mod text and should not be published.

## Tests

Python 3.11 on Windows is the tested environment. The unit tests do not require
model weights, game assets, or network calls:

```powershell
python -m unittest -v test_polyglot integration.test_native
```

The source review passed 34 unit tests. The local game engine was also used to
check the interface catalog across all 17 locales. These checks do not establish
compatibility with every mod, computer, game update or translation service.

## Building

See `BUILDING.txt` for the CPU build procedure. After installing requirements in
each virtual environment, explicitly run `tools/prepare_ctranslate2.py`. It
replaces CTranslate2 4.6.0's legacy Windows `pkg_resources` directory lookup with
the standard library equivalent, allowing current setuptools. It refuses to
modify a package outside the active virtual environment.

The multilingual prototype additionally needs:

```powershell
.venv/Scripts/python.exe tools/prepare_multilingual.py
.runtime-venv/Scripts/python.exe tools/build_release.py
.runtime-venv/Scripts/python.exe integration/build_native.py
```

These are build tools for studying the prototype; they do not create a supported
Workshop code-loading mechanism. No executable download is published here.

## Licensing

`LICENSE.txt` covers the original project code and terminology. Dependencies and
model weights retain their upstream licenses. See `THIRD-PARTY-NOTICES.txt` and
`integration/UI-LOCALE-NOTICE.txt`; generated model folders contain provenance
and license files. Model preparation disables remote model code and checks
upstream LFS hashes. License notices do not grant rights to third-party mod
content or imply endorsement by Binogure Studio, Valve or translation providers.
