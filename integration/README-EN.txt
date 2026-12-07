SOURCE REVIEW NOTICE
The native integration below is experimental and unsupported by the game developer.
This repository contains source code only; the installation instructions describe historical local builds.

CGS POLYGLOT 0.3.1 — CITY GAME STUDIO MOD TRANSLATION

Windows x64; validation target: Steam / City Game Studio 1.29.1, Godot 2.1.
Independent project, not affiliated with Binogure Studio, Valve or Translated.

INSTALL ONCE
Close the game. Extract the complete archive. Run CGS-Polyglot-Setup.exe
beside its payload folder, check the detected game folder and click Install.
Start the game, open Mods, enable the first CGS Polyglot card, and choose
Translation settings. Select a target language and Offline or Online.
Wait for completion. No separate worker launch is needed.
A Workshop subscription alone cannot run this executable mod or installer.
One-time installation is required. Administrator access is normally unnecessary.

LANGUAGES AND COVERAGE
English source text to all 17 game-menu languages: English, French, Russian,
Spanish, German, Portuguese, Italian, Dutch, Japanese, Simplified Chinese,
Polish, Brazilian Portuguese, Turkish, Korean, Czech, Ukrainian and Thai.
Selecting English displays source English text without provider requests.
The mod interface follows the game language in all 17 languages, including
live language changes without a restart.
Supported localized mod fields: translation dictionaries, engine features,
store features, themes, events/descriptions/buttons, difficulty, speed, map
sizes and magazine reviews. Only enabled Workshop mods are read.
Names of companies, platforms, games and people, IDs and balance values are
retained. Image text and Steam page descriptions are outside this scope.
Non-English source text is outside the automatic translation scope.
Author translations are retained, except engine technology names covered by
reviewed terminology. Russian includes 239 reviewed terms. Machine translation
can contain mistakes; quality varies. Professional localization is not guaranteed.

OFFLINE EDITION
Includes multilingual M2M100 INT8 and specialized English-Russian OPUS-MT.
CPU inference; no GPU, internet, keys or account required. Initial translation
may take several minutes. Both Portuguese targets share a Portuguese model
offline; regional vocabulary distinctions are not guaranteed.
The Offline edition also permits explicitly selecting Online.

ONLINE EDITION / PRIVACY
Smaller archive without models. Official anonymous MyMemory/Translated API,
no keys or account. The service publishes a 5000-character daily IP quota;
the mod conservatively limits new requests to 4800, with sequential calls.
Shared IPs/VPNs can share the quota. No quota bypass. Errors are shown and
completed translations stay cached. Provider availability is external.
Only choosing Online sends extracted English mod text to MyMemory.
Savegames, Steam account details and filesystem paths are not sent.
The provider sees the network IP and may store text under its terms.
There is no separate telemetry service in this mod.
https://mymemory.translated.net/terms-and-conditions
https://mymemory.translated.net/doc/usagelimits.php
https://mymemory.translated.net/doc/spec.php

CONTROLS / STORAGE
The Mods card switch disables translation and background jobs and hides the
separate menu entry. The switch, target and mode persist across restarts.
Original turns off translation but leaves settings accessible. Already open
game windows sometimes need reopening after changing/disabling translations.
The base game's interface language is not changed by the mod.
Enabled mods are checked about every 30 seconds; Refresh checks immediately.
Settings/jobs: %APPDATA%\Godot\app_userdata\CityGameStudio\cgs-polyglot
Cache/quota: %LOCALAPPDATA%\CGSPolyglot\native
Terms: <game folder>\Polyglot\glossary_en_ru.json
Optional dictionaries: %LOCALAPPDATA%\CGSPolyglot\native\overrides-<code>.json
Example: overrides-fr.json, a JSON object mapping English text to translations.
Keep placeholders and tags intact. Refresh after editing. Overriding existing
author translations is supported for technology names. Nothing is auto-published.

UPDATE / UNINSTALL
Close the game. Run Setup from the complete new archive to update.
Edited files that must be replaced are backed up beside the game in
CGS-Polyglot-backup-<date>. Custom dictionaries and caches are retained.
Uninstall removes only unchanged owned files; edited/unrelated files stay.
The original override.cfg is restored, or only our block is removed if other
programs changed that config later. Game EXE/PCK files, subscribed mods and
savegames are not modified. Reinstall after game verification if needed.

TROUBLESHOOTING
Missing card: verify the game path, repeat installation and restart the game.
Missing glyphs: report the target language/screen; fonts come from the game.
Error/stall: Stop, then Refresh. Check the job status/error.txt under settings.
Do not publicly upload entire caches: they contain text from subscriptions.
Offline unavailable: install the full Offline edition instead of Online.
Game updates can change menu internals and require a compatibility update.

WORKSHOP / RIGHTS
The standard Workshop JSON loader does not execute additional code. This mod
uses a Godot override.cfg autoload and an automatically launched hidden worker.
It is not Subscribe-and-play. Obtain the developer's permission to distribute
an executable bundle in this game's Workshop: contact@binogure-studio.com.
The developer has confirmed that executable Workshop mods and override.cfg integration are not supported. This integration is retained as an experimental prototype for source review, not an approved Workshop release. Nothing is published automatically.
Original code/terminology: MIT. OPUS-MT en-ru: Apache-2.0. M2M100 418M: MIT
according to the pinned model card. Dependency/model licenses and provenance
are included. Game assets, fonts and subscribed mod JSON are not redistributed.
Licenses do not guarantee freedom from every possible third-party claim.
