# Watchdog Desktop licensing

## Scope

The [Mozilla Public License 2.0](LICENSE) (MPL-2.0) applies to Watchdog Desktop’s
source code, including `install.sh`, the launchers, build tools, tests, configuration
examples, documentation and assistant skill. The project includes these files in
source form. Find the matching source for a release that includes this notice
under its version tag in the [public repository](https://github.com/spacekestrel/watchdog).
This notice was added after v0.4.1 and does not change earlier release artifacts.

This Source Code Form is subject to the terms of the Mozilla Public
License, v. 2.0. If a copy of the MPL was not distributed with this
file, You can obtain one at https://mozilla.org/MPL/2.0/.

When distributing a modified version, keep the license notices and make the
source of covered files, including changes to those files, available to your
recipients under the MPL. See sections 3.1–3.4 for the full conditions.
Separate files containing no MPL-covered code can have their own terms.

## Name and artwork

The MPL covers the launcher icon source. Section 2.3 reserves trademark rights
in names and logos. Do not present a fork as an official Watchdog release.

The Cheems terminal illustration (`src/art.txt` in the repository, `art.txt`
in the installer) is excluded from this license grant. Its origin and reuse
terms are unverified. Before redistributing it, obtain permission or replace
the illustration with artwork you can distribute.

## Third-party components

For VLESS, Watchdog runs [Xray-core](https://github.com/XTLS/Xray-core) as a separate
executable. Xray-core is distributed by XTLS under its own
[Mozilla Public License 2.0](https://github.com/XTLS/Xray-core/blob/main/LICENSE).
A private copy keeps that license in `XRAY-LICENSE`.

Users can download Xray separately or select an existing executable. Offline packages include the
unchanged upstream archive, `XRAY-LICENSE` and `XRAY-SOURCE.txt`. The latter
links to the exact upstream source and release. Third-party components and
data files in that archive retain their own terms.
