# Naval Visualization Asset Attribution

These are display assets, not native collision, sensing, terrain or engagement
geometry. They are not relicensed under the repository's Apache-2.0 license.

## DDG-51

- File: `ddg51.glb`
- Title: **1:1 Low poly US NAVY DDG-51 USS Arleigh Burke.**
- Author: **Yi Tsung Lee / WTigerTw**, <https://sketchfab.com/WTigerTw>
- Source: <https://sketchfab.com/3d-models/11-low-poly-us-navy-ddg-51-uss-arleigh-burke-17be09c31c6047e4a5969b68c29eba03>
- License: **Creative Commons Attribution 4.0 International**,
  <https://creativecommons.org/licenses/by/4.0/>
- License/source re-verification: **2026-12-18**. The GLB's embedded attribution
  and the [public model API](https://api.sketchfab.com/v3/models/17be09c31c6047e4a5969b68c29eba03)
  corroborate title, author and license.
- Original download date: **unknown**. The URL was already recorded at Git
  commit `dd22339dfaf18f2ac56a0995df509c528340ec15` in `Temp/Model/resource.md`.
  Re-verification is not presented as the original intake date.
- Tracked GLB: **4,683,556 bytes**, SHA-256
  `3c145961043ecae949818ab30fcf3973ec9f01e0bac045305d8a7d5e1094bab7`.
- Use/modifications: the tracked GLB is used for visualization; the registry
  applies presentation yaw and waterline offsets without modifying its bytes.
  The full historical export/conversion chain is not established, so this
  record does not claim that the GLB is an unmodified original download.

## Procedural auxiliary

The T-AKE registry entry selects the existing procedural ship fallback through
an empty asset path and its configured hull/superstructure dimensions. It loads
no auxiliary GLB. This presentation change does not alter native simulation
truth or promise an accurate T-AKE mesh. The retired temporary Patuxent visual's
source, terms, checksum and Git recovery are retained in the
[asset audit ledger](../audit_ledger.md#usns-patuxent-temporary-auxiliary-visual).
