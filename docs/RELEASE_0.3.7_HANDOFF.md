# Launcher handoff: ps2ase 0.3.7 candidate

## RC3 (2026-12-01)

**Published as a test-only GitHub Pre-release. Not Latest and not an operating release or employee rollout.**

| Field | Value |
|---|---|
| Product / app_id / version | Photoshop ↔ Aseprite / `ps2ase` / `0.3.7` |
| release_id / test tag | `0.3.7-rc3-ac0d5d9` / `v0.3.7-rc3-ac0d5d9` |
| Product source | `ac0d5d96c4f33859f18e191e3eef63cc280fd1f2` on `codex/photoshop-2027-candidate-20261124` |
| Test download | [Pre-release](https://github.com/rodetoast/PS2ASE/releases/tag/v0.3.7-rc3-ac0d5d9) · [ZIP](https://github.com/rodetoast/PS2ASE/releases/download/v0.3.7-rc3-ac0d5d9/ps2ase--0.3.7-rc3-ac0d5d9.zip) · [SHA256SUMS.txt](https://github.com/rodetoast/PS2ASE/releases/download/v0.3.7-rc3-ac0d5d9/SHA256SUMS.txt) |
| Local package root | `C:/Dev/PS2ASE-release-0.3.7-rc3-20261201/` |
| `ps2ase--0.3.7-rc3-ac0d5d9.zip` | 59,384,136 bytes / SHA-256 `1FB75F6656C44B2F92106E97F3F30CE420248456A18E5168C865DAB8122C851B` |
| `dist/bridge_ui.exe` | 59,797,488 bytes / SHA-256 `688716F07540EBE689FCA6B3766780363551748D0869B23BCBB7BC47842538A2` |
| ZIP / launch | Windows x64 PyInstaller Onefile, ZIP root contains only `bridge_ui.exe` and `RELEASE_v0.3.7.md`. Launch EXE from installation directory. |

Both original files were uploaded without rebuilding and verified by authenticated draft and unauthenticated HTTPS downloads. The checksum file is 183 bytes, SHA-256 `9A1BD96368B60D83B33A6CA8661895C94AC886F72D861887B56E9F439F6B4B44`. GitHub's tag resolves to the source commit above. Latest and RC2 release assets were unchanged.

On the test PC, verify the downloaded ZIP and then the root `bridge_ui.exe` against the `dist/bridge_ui.exe` line in the checksum file. Use a separate writable folder and test profile. For launcher testing, preserve `%APPDATA%/Ase-PS-Bridge`, `%APPDATA%/Aseprite` and writable `temp/` beside the EXE. Do not alter the operating release, signed catalog, Trust or other approvals.

- Text only: Korean, English and Japanese refer to the real Aseprite copy practice document without an incorrect PNG label. The PSD uses the existing four-layer instructions; the genuine PNG fallback still has its PNG instructions.
- Verified on the developer PC: 39 guide tests, 5 Aseprite batch tests using the EXE's extracted resources, start-up in a disposable profile, ZIP and embedded EXE integrity, PE x64 metadata, Splash and 15 assets byte-identical with RC2.
- The actual RC3 Windows EXE, Photoshop 2027 (28.0.0) and Aseprite 1.3.18.6 passed Normal in both directions. Used the real Windows clipboard, host CLI/COM, and native Bridge controls with synthetic documents only. Visible RGBA, alpha and positions matched. The EXE opened the bundled PSD copy and exported four selected layers; its bundled F4 Lua pasted the four cels in Aseprite batch with matching per-layer pixels, order and coordinates. During practice the native clipboard text hash, change number and ordinary Bridge job listing stayed unchanged.
- [Final independent RC3 check](https://github.com/rodetoast/southpaw-development-hub/issues/3#issuecomment-7300983306) passed on Windows 11 build 26200.9974 with Aseprite 1.3.18.6. It checked the public package, startup with copied RC2 preferences, preserved Lua/keymap hashes, and the corrected practice-document notice against the actual opened file. Issues #1–#3 are closed. Aseprite host transfers on the developer PC used batch; physical F4/F5, earlier Photoshop versions and all DPI conditions were not retested. The [independent RC2 package evidence](https://github.com/rodetoast/southpaw-development-hub/issues/3#issuecomment-7300482217) covers unchanged setup and Trust behavior.

### Launcher acceptance: 0.3.6 to 0.3.7

Product acceptance and the isolated launcher installation checks are complete. [Launcher acceptance results](https://github.com/rodetoast/creative-group-launcher/blob/2a98b9cabb4a8d35d2f11bc4445af45ab72464fd/docs/PS2ASE_0.3.7_LAUNCHER_ACCEPTANCE.ko.md). The historical test plan follows. This plan grants no authority to sign with a production key, create a release draft, publish or roll out to employees. Follow the [central release guide](https://github.com/rodetoast/southpaw-development-hub/blob/main/docs/RELEASE_GUIDE.md).

1. **Reconfirm the baseline.** Rod operates [catalog 16](https://github.com/rodetoast/creative-group-releases/releases/tag/rodetoast-catalog-000016), repository ID `1462539740`, catalog ID `creative-group-launcher-rodetoast-1462539740`, sequence 16, launcher 0.2.3 / Bootstrap v4. This review checked the matching public digests and pinned Ed25519 signature. [Toast catalog 9](https://github.com/toast-source/creative-group-releases/releases/tag/production-catalog-000009), repository ID `1447701732`, remains the compatibility channel. Refresh the baselines and stop on drift. Do not modify either channel during acceptance.
2. **Import the immutable RC3 ZIP.** Download the exact ZIP above and compare byte count, ZIP and embedded EXE SHA-256. Use the current approved-ZIP import/installer path, not an old one-off publisher. In an isolated catalog fixture, update only `ps2ase`: display name **Photoshop ↔ Aseprite**, version `0.3.7`, release ID `0.3.7-rc3-ac0d5d9`, build ID equal to the source commit above. Preserve category, icon `bridge.ico`, `package_type=onefile`, `executable_relative_path=bridge_ui.exe`, `working_directory_relative_path=.`, `required_paths=[]`, and `preserve_paths=["temp"]`. Do not add a launcher-GUI manifest to this tool ZIP. Verify the launcher list and details show the new name on one existing app entry, with no duplicate app or shortcut.
3. **Upgrade an isolated real 0.3.6 install.** Use the signed Rod16 package `ps2ase--0.3.6-team-6e84645.zip` as the installed starting point. Snapshot the app root, current pointer, receipt, existing shortcut target/arguments, APPDATA settings, script/key/Trust files and synthetic `temp/` data. Stop Bridge only after any transfer ends. Update using the existing launcher and verify the same app root, correct 0.3.7 receipt/entrypoint/current selection, former shortcut behavior and preserved data. The release directory may change under the same app root; `active_temp_path` may follow the new path. External APPDATA is not moved by the launcher. Confirm no unexpected preference resets, script reinstalls or changes to host documents. Only eligible declared data migrates; old payload stays intact and executable/script files must not migrate.
4. **Clean install and failure recovery.** In a second empty test root, install and launch from the launcher and shortcut; verify the entrypoint and working directory, with no need to start Photoshop/Aseprite. In a disposable copy, separately inject bad package bytes or early cancellation, then an installer commit interruption with a recovery journal. Verify no broken current pointer, original 0.3.6 receipt, launchability, preserved data and other tools unchanged; retry with the same valid bytes. A failed new install must not expose a half-installed tool. Distinguish app transaction recovery from catalog rollback: never downgrade the trusted sequence to recover. For a running Bridge, confirm the installer refuses or safely defers before changing the install; do not force-close a user process.
5. **Verify Rod and Toast boundaries.** Test using non-production roots, provider fixtures and test trust only. If an isolated existing Toast Bridge topology is available, check that the old entrypoint/shortcut still resolves correctly and the Rod fixture is consumed only through the existing authorized bridge; unmigrated Toast remains on its current catalog. Compare IDs, versions, package metadata and asset digests for the other apps and launcher against the baseline. Do not change shortcuts outside test folders, Bootstrap, trust keys or the production release URLs.
6. **Return evidence; request separate publication approval.** Report the exact ZIP hash, starting catalog IDs/sequences, launcher version, upgrade/new install/run/recovery outcomes and any unverified cases. Only after approval may the launcher owner prepare/sign a new Rod sequence against the then-current Latest, stage and verify the exact assets, and publish. Do not overwrite sequence 16, repoint production to the PS2ASE Pre-release, alter the Toast channel, or advance a rollout before approval. Do not rerun product features in this launcher task.

### Launcher acceptance results (2026-12-01)

[Windows launcher evidence](https://github.com/rodetoast/creative-group-launcher/blob/2a98b9cabb4a8d35d2f11bc4445af45ab72464fd/docs/PS2ASE_0.3.7_LAUNCHER_ACCEPTANCE.ko.md). Rod16 / Toast9 signed baselines and the exact RC3 bytes were verified. In isolated Windows roots, the original package passed update from 0.3.6, clean install, actual executable startup, active-app update protection, corrupted-package rejection, early cancellation, and interrupted commit recovery with the same RC3 retry. The reconstructed Toast Bridge path and existing shortcut command passed. An explicit Create Shortcut action after the display-name change creates a second differently named link; existing links continue to work. The isolated result was accepted as the release basis. See the production publication below.


### Rod17 production publication (2026-12-01)

[Rod catalog 17](https://github.com/rodetoast/creative-group-releases/releases/tag/rodetoast-catalog-000017), release ID `464392452`, is the Rod Latest. The original RC3 ZIP, 59,384,136 bytes and SHA-256 `1fb75f6656c44b2f92106e97f3f30ce420248456a18e5168c865dab8122c851b`, is distributed as version 0.3.7 under `ps2ase`. Both Draft and public downloads passed asset hash and operational Ed25519 verification. Rod16 and Toast Bridge provider policies accepted Rod17. Toast9, trial11, Setup, launcher binaries and the four other tools were preserved. Employee PC rollout and post-publication host operation were outside this run. The user accepted the additional link on explicit shortcut recreation. [Publication evidence and asset hashes](https://github.com/rodetoast/creative-group-launcher/blob/codex/workspace-refinement-20261125/docs/PS2ASE_0.3.7_LAUNCHER_ACCEPTANCE.ko.md#rod17-운영-배포-2026-12-01).

## RC2 (2026-11-27)

**Test-only GitHub Pre-release. Not Latest and not an employee rollout. No operating release or signed catalog change.**

| Field | Value |
|---|---|
| Product / catalog display | Photoshop ↔ Aseprite |
| app_id / version | `ps2ase` / `0.3.7` |
| release_id | `0.3.7-rc2-eadff73` |
| Product source | [eadff73280bfb7b9dd491af406d6c3d4385e6e5a](https://github.com/rodetoast/PS2ASE/commit/eadff73280bfb7b9dd491af406d6c3d4385e6e5a) on `codex/photoshop-2027-candidate-20261124`; later docs-only changes are not build inputs |
| Test download (2026-12-01) | [GitHub Pre-release](https://github.com/rodetoast/PS2ASE/releases/tag/v0.3.7-rc2-eadff73) · [ZIP](https://github.com/rodetoast/PS2ASE/releases/download/v0.3.7-rc2-eadff73/ps2ase--0.3.7-rc2-eadff73.zip) · [SHA256SUMS.txt](https://github.com/rodetoast/PS2ASE/releases/download/v0.3.7-rc2-eadff73/SHA256SUMS.txt) |
| Local original | `C:/Dev/PS2ASE-release-0.3.7-rc2-20261127/ps2ase--0.3.7-rc2-eadff73.zip`; not rebuilt for publication |
| ZIP bytes / SHA-256 | 59,384,190 / `4990E0D607B0C23F608F9EB71B9FF73580D93EE9BF99F59521F1E71D233CE1DB` |
| EXE bytes / SHA-256 | 59,797,103 / `EF956480C0769C924D18B19A73F3F02206258C5BA68F7557D3C70857226925F4` |
| ZIP root / entrypoint | `bridge_ui.exe` and `RELEASE_v0.3.7.md` only; launch `bridge_ui.exe` from its installation directory |
| Build | Windows x64 PyInstaller 6.22.3 Onefile with bootloader Splash; Python 3.12.14, PySide6 6.12.0, Pillow 13.0.0 |

`handoff.json`, `SHA256SUMS.txt`, and `archive-check.json` are beside the ZIP. Build/smoke logs, caches, and test profiles are not part of the delivery. The RC1 local EXE and ZIP still match their recorded hashes.

Both uploaded assets were downloaded again from the draft and then from the public HTTPS URLs. Their sizes and SHA-256 values matched the local originals. The public ZIP's embedded EXE also matched. The checksum asset is 183 bytes, SHA-256 `35A6B37861B4E44ECAB36BCDD8F4178E4DC1614D9DFDF2C431ED934CBDC6C17D`. The tag resolves to the product source above; the source repository had no Latest before or after publication.

- Preserve `%APPDATA%/Ase-PS-Bridge` (settings/logs), `%APPDATA%/Aseprite` (scripts/keys/permissions), and writable `temp/` beside the EXE. Stop Bridge before switching its files; do not close host apps or remove data as part of an update. Retain the existing launcher install and working directory contract.
- RC2 compares installed scripts to bundled files but does not install or update scripts or F4/F5 at startup. Use the guide or Settings to confirm the change after Aseprite closes; preserve backups, conflict checks and existing Trust. Script access prompts are answered in Aseprite. Photoshop JSX warnings remain enabled unless the user chooses otherwise.
- 158 source tests passed (0 skipped). Verified PE x64 GUI, icon, display name and 0.3.7 version resource, bootloader Splash, required Qt/COM binaries, and all 15 assets/scripts byte-for-byte, including the PSD, Aseprite exercise and font license. Verified ZIP integrity and embedded EXE hash. Isolated Onefile startup reached `STARTUP_INTERACTIVE` without an exception or Aseprite profile writes. This was an offscreen startup with existing settings, not a visual or host-interaction test.
- Reused earlier Photoshop 2027/Aseprite host evidence and independent source results for [#1](https://github.com/rodetoast/southpaw-development-hub/issues/1#issuecomment-7212264991) and [#2](https://github.com/rodetoast/southpaw-development-hub/issues/2#issuecomment-7216568479), both closed. The independent input tests used Windows automation, not physical keys. RC2 packaged host transfers and cross-PC setup are pending; Photoshop 2026 and older were not retested.

### Test PC: exact RC2 package

1. Download the ZIP and checksums above. Verify the ZIP before extraction and then verify the root `bridge_ui.exe` against the `dist/bridge_ui.exe` line in the checksum file. Extract to a separate writable Windows x64 folder; do not replace RC1 or the installed operational version.
2. Use an isolated APPDATA profile and synthetic data. Verify bootloader Splash handoff, first-run language/guide, icon, font, tutorial images, exercise files and startup with existing settings. Compare settings and Aseprite script/key files across startup to confirm there are no unapproved writes.
3. With the test Aseprite closed, explicitly approve installation or update. Verify script hashes against the product commit and verify shortcut/backup behavior. Use only the test profile to approve script access, then verify F5 practice and F4 on active/closed Unicode practice tabs. Check that guide completion and restart preserve unrelated clipboard data.
4. Report package SHA, Windows/Aseprite versions and outcomes. If Photoshop is unavailable, leave packaged Photoshop transfer pending; confirm on the development PC only if needed, with an isolated Normal Copy/Paste case and direct user confirmation of any host prompt.
5. Launcher owner: check import, retained paths, upgrade/start/rollback using this exact ZIP. Make no operational catalog/signing/Latest change without separate approval.

## RC1 archive (2026-11-24)

Prepared 2026-11-24. **Not an operational release or employee rollout approval.**

| Field | Value |
|---|---|
| Product | Ase-PS Bridge Pro |
| app_id | `ps2ase` (unchanged) |
| Product version | `0.3.7` |
| Candidate release_id | `0.3.7-rc1-74f57bb` |
| Source commit | `74f57bbf9c01443d1eda6267559762a1088a9236` |
| Source branch | `codex/photoshop-2027-candidate-20261124` |
| ZIP filename | `ps2ase--0.3.7-rc1-74f57bb.zip` |
| ZIP bytes | `55955225` |
| ZIP SHA-256 | `E6A3E7EC192E8419DBF12FF93D2C0E580A872B38AFC4BC2E61CA80F6191D965A` |
| EXE filename | `bridge_ui.exe` (unchanged) |
| EXE bytes | `56345607` |
| EXE SHA-256 | `83151642F94B59B4AAC9801C70AE3EC47199DF9B623365EA79A15A0478AE039E` |
| Packaging | Windows x64 PyInstaller Onefile; ZIP root contains EXE + RELEASE_v0.3.7.md only |

The local candidate and `handoff.json`/`SHA256SUMS.txt` are under `C:/Dev/PS2ASE-release-0.3.7-20261124/`. They are not committed. The source commit identifies the code/spec/resource inputs. Subsequent documentation-only commits do not change these bytes; do not rebuild or replace this same release_id with different bytes.

## Existing install/update contract

- Preserve app_id and launch `bridge_ui.exe` with its installation directory as working directory. No rename, icon change, new daemon or launcher readiness protocol was introduced.
- Preserve `%APPDATA%/Ase-PS-Bridge` (settings/logs), `%APPDATA%/Aseprite` (scripts/keys/permissions), and writable `temp/` next to the EXE. Do not reset settings or first-time Trust on update.
- Stop Bridge before switching its installed files. Do not terminate user Photoshop/Aseprite processes. Avoid updating while a transfer is active; preserved clipboard payloads can reference the previous temp path.
- Keep the current launcher's existing installation/retained-path policy; do not invent a new manifest/Bootstrap contract for this legacy onefile package.
- RC1 used startup script synchronization. This describes that historical binary only; RC2 uses the explicit approval policy above. Trust remains a separate user approval.
- External JSX execution warnings remain enabled unless the user independently configured them. The user must approve actual requests; unanswered prompts can time out and are not silently retried.

## Verified versus pending

113 automated tests pass, no skips. Real Photoshop 2027 28.0.0 / Aseprite 1.3.18.6 synthetic tests cover the three modes x three Aseprite alignments, order/frames/empty rows, actual reverse Copy/Paste and alpha/rendered-pixel comparison. The packaged EXE's Normal Copy/Preview and reverse Paste also pass. Installed-version list distinguishes 2026 and 2027 and restores the exact saved 2027 target.

Older Photoshop real runtime, existing GUI F4/F5 and initial Trust, every DPI/Windows combination and production PSD variations remain unverified in this task. See [detailed evidence](PHOTOSHOP_2027_VALIDATION.md) and [employee release notes](../RELEASE_v0.3.7.md).

## Launcher owner's next steps

Import this exact ZIP, verify size/hash/entrypoint and retained paths, and perform the launcher-specific upgrade/start/rollback checks. Source push is not catalog approval. Catalog signing, sequence increment, operational GitHub publication/Latest and employee rollout require separate approval in the launcher project. Operational PS2ASE remains 0.3.6 until then. No v0.3.6 tag was changed and no new release tag was created here.

## Historical RC1 central hub synchronization note

Project source/handoff development commits were pushed to PS2ASE. Hub summary/list changes are committed locally as `9338317` on `codex/ps2ase-2027-candidate-20261124`, but push was denied with HTTP 403 for the sole configured account `toast-source`. No credentials or access controls were changed. `development-hub-ps2ase-2027.patch` is beside the candidate for an authorized hub maintainer. The operational hub main and its remote development branch have not been updated by this task.
