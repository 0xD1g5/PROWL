# Screenshot manifest

This manifest records where every PNG in `docs/screenshots/` came from, so a stale shot can be spotted
and retaken. Every shot is of the synthetic harbor-loop demo produced by `scripts/make_demo_session.py`,
never of a real capture. Each row gives the theme, the route and query string to open, the viewport,
which bundle was served (a `npm run build` bundle through `prowl serve`, never the dev server) and the
SHA-256 of the PNG's bytes (so the image can be checked against its row). See "Maintaining the docs" in `docs/developer.md` for how to retake
one.

The shots use the docs database: the two harbor drives plus the deliberately broken drive, ingested in the
documented order. Session id `1` is `demo-harbor-loop-airodump` (the airodump drive, 12 Sep 2026), session
id `2` is `demo-harbor-loop-kismet` (the Kismet drive, 19 Sep 2026) and session id `3` is
`demo-harbor-loop-broken` (26 Sep 2026: no GPS track and one failed checksum, which is the failed-integrity
card on the session list). The Data column says which drive each shot is of, chosen for what the guide text
beside it describes: the Kismet drive for the tables, the clustered route map, the posture page and the
report (it carries every security class, the PQC buckets and a mobile access point with probing clients),
and the airodump drive for the tier shot and the two no-frills map shots (it is the one with interpolated
positions). The saved query and the report named below were created through the API
(`POST /saved-queries`, `POST /reports`). The `q` value on `/app/query` is the saved query's JSON tree,
percent-encoded in the address bar and shown here decoded: security any of WEP, Open, WPA2, and SSID
contains `PROWL-DEMO`. Any summary figure across all drives reads the docs database: 3 sessions, 55 unique
access points and 37 unique clients.

Every shot exists twice, once per theme. A light shot is `<name>.png` and its dark twin is
`<name>-dark.png`; the Theme column says which, and a twin repeats the route, query and viewport of its
light shot. Dark shots are captured with `prefers-color-scheme: dark` emulation and never by seeding the
stored `prowl.theme` choice, so each one is what a visitor with a dark system setting sees. Every shot is
1280x800, except the phone pair (`route-map-phone.png` and `route-map-phone-dark.png`) at 375x667. Where the
page is taller than the frame, content the guide describes below the fold gets a second shot
(`<name>-lower.png`), scrolled to that part; the Query column records the scroll. The browser time zone is
fixed to the demo's UTC-4 offset (`Etc/GMT+4`), the stored times (ingest time of the three sessions, the
saved query and the report) are pinned to 26 Sep 2026, 15:30 UTC, and the report's Computed line is served
from the same pinned clock, so every date and time in every shot reads one of the three harbor-loop dates.
`tests/test_docs_drift.py` checks the Theme and Viewport columns and each PNG's real pixel size.

The only access point the collector flags as the operator's own (`is_self`) is an invented one in the broken
drive; no real network name enters the demo data. Two rules stay as defence in depth and keep the hide-self
control demonstrated: every per-session view (`/app/sessions/<id>/...`) is shot with `hide_self=1`, and the
query-builder shots are limited to the `PROWL-DEMO` SSID prefix. The invented self AP may appear in the
query-builder results because it carries that prefix, with its name cut short and a `self` tag.
`tests/test_docs_drift.py` fails on a row that breaks either rule, so keep them when retaking a shot.

| File | Theme | Route | Query | Viewport | Build | Data | SHA-256 |
| ---- | ----- | ----- | ----- | -------- | ----- | ---- | ------ |
| session-list.png | light | `/app/sessions` | none, top of the page | 1280x800 | CARTO key | make_demo_session.py docs database, all three drives | a683a38af3df72400ae3592fdb3a89bb7a90bdf6258df7dda38ae25aae36c471 |
| session-list-dark.png | dark | `/app/sessions` | none, top of the page | 1280x800 | CARTO key | make_demo_session.py docs database, all three drives | a29aadf2f77d735c705dbf3a4ce1df037c3c4836ae65194d5e023e07d639c64d |
| session-list-lower.png | light | `/app/sessions` | none, scrolled to the bottom of the page so the Kismet and airodump cards show | 1280x800 | CARTO key | make_demo_session.py docs database, all three drives | 694a6746adc53acdc12fbf9e937ffc034d44117f2696bd5206791bf236f2f97b |
| session-list-lower-dark.png | dark | `/app/sessions` | none, scrolled to the bottom of the page so the Kismet and airodump cards show | 1280x800 | CARTO key | make_demo_session.py docs database, all three drives | e6d6b4d7b72eceed380dd65bb04c5748778d32b8660600c3ea67d89a1be118b6 |
| network-table.png | light | `/app/sessions/2/networks` | `hide_self=1&sort=security_class&dir=asc`, top of the page | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | b8f9cbd43a79ad87d08b54a0267c5e1eb6284534c6cdcfc606ee3e9e76b6a78d |
| network-table-dark.png | dark | `/app/sessions/2/networks` | `hide_self=1&sort=security_class&dir=asc`, top of the page | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | be81e082461140b3c060e6c0b2f34bbc0f700b04b832bce76cbb7fb4ae7a1a09 |
| network-table-lower.png | light | `/app/sessions/2/networks` | `hide_self=1&sort=security_class&dir=asc`, page scrolled so the table header is at the top (the Open, Unknown, WEP, WPA and WPA2 rows show) | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | 3a3eed41b4563cdd546a49817002689ddc7b2838670dade843d3a1f4b277269b |
| network-table-lower-dark.png | dark | `/app/sessions/2/networks` | `hide_self=1&sort=security_class&dir=asc`, page scrolled so the table header is at the top (the Open, Unknown, WEP, WPA and WPA2 rows show) | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | a890fd3ee900b45c473f210d1edcfb290eddcf9e54b2fd0da290d6ee48a42f13 |
| network-detail.png | light | `/app/sessions/2/networks` | `hide_self=1&sort=essid&dir=asc`, the PROWL-DEMO-Shuttle row expanded (its address is not recorded here), Show probed SSIDs on (default), the table scrolled so the panel's BSSID line sits under the header and the associated clients show | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | 82197781589bd01112cd3aeef002cb0be0d5f80e149eabd7360734e779047a1b |
| network-detail-dark.png | dark | `/app/sessions/2/networks` | `hide_self=1&sort=essid&dir=asc`, the PROWL-DEMO-Shuttle row expanded (its address is not recorded here), Show probed SSIDs on (default), the table scrolled so the panel's BSSID line sits under the header and the associated clients show | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | 1bb9a5e7a9774fe1df55784cc5f01d72bc19fd5dbfb4673541ffd67095d9674f |
| route-map.png | light | `/app/sessions/2/map` | `hide_self=1`, fit zoom, legend expanded; the whole track is left of the legend | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | a60013487e87eeeba93b78bd3d32d45eafeec239c2fd554a6241b0d22000f74f |
| route-map-dark.png | dark | `/app/sessions/2/map` | `hide_self=1`, fit zoom, legend expanded; the whole track is left of the legend | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | a8bf8481ca848155bf709e93a3e0c97f18d70b01ca5acce9fa3f2af26fccd112 |
| map-tiers.png | light | `/app/sessions/1/map` | `hide_self=1`, zoomed in on an interpolated AP (three wheel steps at the marker, then panned), legend scrolled so it starts at the cluster note above the tier rows | 1280x800 | CARTO key | make_demo_session.py harbor-loop airodump drive (session 1) | 90cf14fa585fc0215aa69db444eac2cc389ebe57911ecedbb1d7c48fc026371f |
| map-tiers-dark.png | dark | `/app/sessions/1/map` | `hide_self=1`, zoomed in on an interpolated AP (three wheel steps at the marker, then panned), legend scrolled so it starts at the cluster note above the tier rows | 1280x800 | CARTO key | make_demo_session.py harbor-loop airodump drive (session 1) | 939c3073e7bd05bdae37f116b58f26db0b32ec6d54504c8a92e9e5aedf5e8301 |
| pqc-posture.png | light | `/app/sessions/2/pqc` | `hide_self=1`, top of the page | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | 9c5bb6922b6ced7cfd7c7f39602c104c3f808557af0ec4f0f39cfdbf18f89470 |
| pqc-posture-dark.png | dark | `/app/sessions/2/pqc` | `hide_self=1`, top of the page | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | 33dd85d4fd3ae01b02bb3651bc6a144a57c0268e23e53ca2a35e8474894d632a |
| pqc-posture-lower.png | light | `/app/sessions/2/pqc` | `hide_self=1`, scrolled so the "Post-quantum buckets" card is at the top (cards, proportion bar and the bucket table show) | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | 5424b6f67f93be795fce04599853ce69060283da60e2f1c1d72cf9b47db448ed |
| pqc-posture-lower-dark.png | dark | `/app/sessions/2/pqc` | `hide_self=1`, scrolled so the "Post-quantum buckets" card is at the top (cards, proportion bar and the bucket table show) | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | 9f6a5d474c0c338553153e9bb02519b43372c83a4f84c2ffbdc6479d983605aa |
| query-builder.png | light | `/app/query` | `q={"v":1,"match":"all","groups":[{"match":"all","conditions":[{"field":"security","op":"any_of","value":["wep","open","wpa2"]},{"field":"ssid","op":"contains","value":"PROWL-DEMO"}]}]}` | 1280x800 | CARTO key | make_demo_session.py docs database, all three drives (queried across every session) | 01475d4107b65469c284e029aec5e550fb75bdfa497369f95e3a42639cd496e1 |
| query-builder-dark.png | dark | `/app/query` | `q={"v":1,"match":"all","groups":[{"match":"all","conditions":[{"field":"security","op":"any_of","value":["wep","open","wpa2"]},{"field":"ssid","op":"contains","value":"PROWL-DEMO"}]}]}` | 1280x800 | CARTO key | make_demo_session.py docs database, all three drives (queried across every session) | d35496f3f9d7bce6bb8deb7a5a65478fb4e5b04e76a9d515651dfeb72c6a65da |
| query-builder-lower.png | light | `/app/query` | `q={"v":1,"match":"all","groups":[{"match":"all","conditions":[{"field":"security","op":"any_of","value":["wep","open","wpa2"]},{"field":"ssid","op":"contains","value":"PROWL-DEMO"}]}]}`, scrolled so the Results heading is at the top (the matching networks table shows) | 1280x800 | CARTO key | make_demo_session.py docs database, all three drives (queried across every session) | 775c17fba40e40b7b3f3fe696e7ae3505b1c9a3b3496512c7660435ab1ee308e |
| query-builder-lower-dark.png | dark | `/app/query` | `q={"v":1,"match":"all","groups":[{"match":"all","conditions":[{"field":"security","op":"any_of","value":["wep","open","wpa2"]},{"field":"ssid","op":"contains","value":"PROWL-DEMO"}]}]}`, scrolled so the Results heading is at the top (the matching networks table shows) | 1280x800 | CARTO key | make_demo_session.py docs database, all three drives (queried across every session) | 3d2c569a8c0e9189a86a5c11ed170afb709a695ffa0411d2aa9f89d62e4f6975 |
| report-run.png | light | `/app/reports/1` | none, top of the page (report "Harbor loop report" with three sections, session summary, saved query and PQC posture, scope `demo-harbor-loop-kismet`) | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | 81759031e33d9133a86e79b66ea572748e2a3011f6537c658ad7dd7e7ee063f3 |
| report-run-dark.png | dark | `/app/reports/1` | none, top of the page (report "Harbor loop report" with three sections, session summary, saved query and PQC posture, scope `demo-harbor-loop-kismet`) | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | eebaacc1d99c37559d77ddd76d2d7723717a5305168d82834e6dc3c785264af1 |
| report-run-lower.png | light | `/app/reports/1` | none, scrolled so the end of the saved-query section (its last rows and pager) and the start of the PQC posture section share the frame (report "Harbor loop report" with three sections, session summary, saved query and PQC posture, scope `demo-harbor-loop-kismet`) | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | d62558455db4ca64b8a5c83397eaf3cccb8896b07943e027b255eeb39bed0286 |
| report-run-lower-dark.png | dark | `/app/reports/1` | none, scrolled so the end of the saved-query section (its last rows and pager) and the start of the PQC posture section share the frame (report "Harbor loop report" with three sections, session summary, saved query and PQC posture, scope `demo-harbor-loop-kismet`) | 1280x800 | CARTO key | make_demo_session.py harbor-loop Kismet drive (session 2) | e1a75f19ec0050664f8f6892809e83af2fe0ae75bb81784332cc00bfc1948504 |
| map-no-tiles.png | light | `/app/sessions/1/map` | `hide_self=1` | 1280x800 | no key (built with `VITE_CARTO_API_KEY` empty) | make_demo_session.py harbor-loop airodump drive (session 1) | 3aa6adbb30f7e3895f24c0957e24d9948ed5f956ee0d7df6ce36378473b41abf |
| map-no-tiles-dark.png | dark | `/app/sessions/1/map` | `hide_self=1` | 1280x800 | no key (built with `VITE_CARTO_API_KEY` empty) | make_demo_session.py harbor-loop airodump drive (session 1) | 1c8703f26f98e5d532e57e80b0158d17275a2a85a23bc553412cc5b7992a5f16 |
| route-map-phone.png | light | `/app/sessions/1/map` | `hide_self=1`, fit zoom, legend in its narrow-viewport default (collapsed), mobile emulation | 375x667 | CARTO key | make_demo_session.py harbor-loop airodump drive (session 1) | dc36eba6b86e6733ecbc20eb4401c99767b6a2107c80eea8bb6eaa2e60621334 |
| route-map-phone-dark.png | dark | `/app/sessions/1/map` | `hide_self=1`, fit zoom, legend in its narrow-viewport default (collapsed), mobile emulation | 375x667 | CARTO key | make_demo_session.py harbor-loop airodump drive (session 1) | 716d33b6bbe28ff907eb55528718dfed2907be670463143134d8406cfafa9655 |
