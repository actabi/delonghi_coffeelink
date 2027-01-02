# Changelog

All notable changes to this project will be documented in this file.

## [0.3.27] - 2027-01-02

### Added
- **A button per user profile switches the machine's active profile** - the same
  switch the official Coffee Link app offers. One button per profile the machine
  offers, carrying the household's own name for it (`button.<machine>_profile_anna`),
  in the config category.

  The frame pair, verified byte for byte against a capture of the official app
  (`tests/fixtures/soul_properties.json`): the request is
  `0d 06 a9 f0 <profile> <crc16> <unix ts>` on the command property
  (`data_request` on the Soul), and the machine answers
  `d0 07 a9 f0 <profile> <status> <crc16> <ts>` on the response property
  (`data_response`), `status 00` meaning accepted. In the fixture the request
  reads exactly `0d 06 a9 f0 01 d7 c0 69 e8 c5 ee` and the reply
  `d0 07 a9 f0 01 00 3b 3c 69 e8 c5 f0`. The machine's answer to a press shows
  up on the Last Captured Command sensor, as `last_machine_response_hex`.

  **Buttons rather than a `select`, because the machine will not say which
  profile is active.** A change made on its own panel produces no cloud traffic
  whatsoever. Measured on the reference Soul on 2026-09-09, with the machine
  online and publishing: across a panel switch the monitor blob kept advancing
  its timestamp (08:37:39, 08:38:11, 08:41:40) while its contents stayed
  byte-identical at `00 00 00 00 00 07 00 00 00 00 00 00 00`, and both command
  channels stayed frozen at 08:30:55 and 08:30:56. The three contents bytes
  nothing decodes are not the profile, and no other datapoint moves either. A
  `select` exists to show the current option, so it would have shown a value
  that can be silently wrong for hours - and worse, Home Assistant's dropdown
  does not re-send the option it already displays, so the one profile you could
  not set from it would be the one it wrongly believed was already active. A
  button claims nothing and is always pressable.

  Which profiles get a button: the ones the machine gave a name cell. The name
  blobs (`a4 f0`, and `aa f0` for custom slots) turn out to be 21-byte cells per
  slot - 20 bytes of NUL-padded UTF-16BE text plus one metadata byte, an icon id
  on profiles - read off an untruncated reference Soul on 2026-09-08; the old
  parser stopped at the first NUL and named slot 1 only. That machine shows
  three profiles yet publishes recipes and priority lists for five, and its name
  blob for slots 4-5 is a bare NUL, so those two are firmware capacity rather
  than choices. A slot with a blank cell still gets a button, labelled with the
  machine's own default `Profile N`. Only a machine whose name blobs cannot be
  read at all, such as the truncated reference dump, falls back to a button for
  every witnessed slot. Pressing a button for a slot the machine does not offer
  raises `unknown_profile`, naming the ones it does.

  On the Eletta Explore the frame carries the same 4-byte session tail standby
  carries, but profile switching is **untested** on the Eletta over the cloud.
  The `a9f0` family stays excluded from the Dump Recipe Datapoints diagnostic.

### Changed
- **Removed an unused duplicate `PLATFORMS` list from `const.py`.** Two lists
  with the same name, one of them read by nothing, is exactly how a new platform
  ends up registered in the wrong one. Only the list `__init__.py` loads remains.

### Fixed
- **Eletta Explore: Machine Status no longer drops to `unknown` just because the
  machine is quiet (#79).** The Eletta is not prompted for its status. It publishes
  when something changes, not on a timer: nothing in standby (a reporter saw ~6 h of
  silence) and nothing while idle and awake until its auto-off reports (~30 min). Since 0.3.23 any report older than
  3 minutes was shown as `unknown`, so the sensor flickered while the machine was
  on and sat on `unknown` in standby.

  Now, on the Eletta family only, the last report is held while the cloud
  positively reports the machine `Online` and the poll loop is alive: `standby`
  for as long as that holds, any other status for up to 4 hours
  (`ELETTA_ACTIVE_MAX_AGE`). The Soul is unchanged - there silence is still the
  signal for a wedged cloud link (#14). The `stale` attribute stays honest, a new
  `held` attribute says when the state is an old report, and `last_reported_status`
  always carries the last decoded status name.

  Trade-off: if an Eletta's cloud link wedged while still reporting `Online`, a held
  `standby` would not be flagged until the machine goes Offline. A periodic session
  keepalive (as the Soul has) was tried on a real Eletta and did not make it report,
  so it is not part of this change.

  Contributed and tested on a real machine by @MazzoneN (#83), from a detailed
  report by @hansw1204 (#79) - thank you both!

  On top of that work, an active status (`ready`, `rinsing`...) is not held across
  a new cloud connection: a machine that was unplugged and plugged in again would
  otherwise show `ready` for hours. `standby` still is.
- **Setup no longer fails when the account also holds a non-coffee appliance.**
  A De'Longhi account can include other Ayla devices, e.g. a Pinguino air
  conditioner (`oem_model=DL-pac`), which expose neither `data_request` nor
  `app_data_request`. Its first refresh used to raise `ConfigEntryNotReady` for
  the whole entry, so the coffee machine next to it never came up. Such devices
  are now skipped with a warning; any other error (cloud outage, auth) still
  makes the entry retry, and an account with no supported machine at all is
  reported as such. Report and fix by @gregorstreng-ship-it (#76, #77) - thank
  you!

  On top of that fix, a model the integration knows, and any machine it has
  already set up in this Home Assistant, is never skipped. When the cloud answers
  once with an empty or partial property list, a real coffee machine looks
  exactly like an air conditioner; skipped, it would stay missing until the next
  reload. It is retried instead, as before. The warning never shows a serial
  number.
- **The region choice in the setup form was English in every language.** Its
  two options are now translated like the rest of the form.
- **Refused credentials start re-authentication instead of endless retries.**
  Every sign-in is a full Gigya password login, and Gigya locks an account after
  repeated failures (403120). A wrong password used to be retried forever behind
  `ConfigEntryNotReady`, and the poll signed in again every 30 seconds. Now a
  refusal raises `ConfigEntryAuthFailed` (at setup and while polling), Home
  Assistant shows a re-authentication form, and the client remembers the refusal
  so buttons and services do not try the same password again either.

  Only failures that say nothing about the credentials are retried: network
  errors, Gigya 5xxxxx, 403048 (rate limited) and 403002 (the host clock is
  off), and Ayla SSO 408 / 429 / 5xx.
  A temporary sign-in failure waits 1, 2, 4 ... up to 15 minutes before the next
  try instead of the next 30-second poll. The wait is set on the poll interval,
  because a failure the coordinator tolerates never reaches Home Assistant.

  The form says what to do: a locked account (403120), a host clock that is off
  (Gigya 403002 on getJWT, "Request has expired") and Ayla refusing the session
  after Gigya accepted the password each get their own message. The last one
  does not ask for the password at all: setup says so and is retried by Home
  Assistant, and while polling it tries again after 30 minutes. Contributed by
  @rgerr (#70, from #66) - thank you!

  Three cases were changed on top of that work, so that the integration always
  recovers alone once the cause is gone: a wrong host clock (common just after
  a power cut) no longer asks for a password that was right all along, an Ayla
  refusal during setup no longer stops the integration until a manual reload,
  and an internet outage keeps the normal 30-second poll instead of waiting up
  to 15 minutes.

## [0.3.26] - 2026-10-28

### Added
- **North American accounts (#60).** The integration only ever talked to the
  European Ayla cloud. Coffee Link sign-in is global, so a US or Canadian
  account logged in without complaint and then listed no machine at all:
  "No DeLonghi devices found on this account". The setup form now has a
  **Region** field - *Europe* (default) or *North America* - which selects both
  the Ayla endpoints (`user-field` / `ads-field.aylanetworks.com`) and the
  app credentials that cloud expects; the two regions use different pairs.

  Existing installations carry no region and stay on Europe, with no migration
  and nothing to re-enter. The "no machine found" error now suggests trying the
  other region, since that is what it means nine times out of ten.

### Fixed
- **CI validation was red since 0.3.24.** Current Home Assistant rejects a
  `device` filter on a service `target:` ("use a device selector instead").
  The three services now filter on the integration's entities, which the
  target picker still resolves to the machine they belong to; the handlers
  already mapped an entity back to its device, so calls behave the same. The same fix
  had been sent as #52 by rasmusbe on 2026-09-09 and sat unreviewed - thanks.

## [0.3.25] - 2026-09-09

### Fixed
- **The device page's "Visit" link went to a 404.** It pointed at the machine's
  own IP. The Ayla Wi-Fi module does listen on port 80 - so the link looked
  plausible, and DNS and ping both agree - but it serves nothing: every path
  answers `404 Not Found`, verified on the reference machine. There is no device
  web UI behind that address on any model.

  The link goes to the project instead, which is where a user clicking it from a
  machine that is misbehaving actually needs to end up. `lan_ip` is still
  collected and still reported; it is simply no longer offered as somewhere to
  click. A test keeps the three platforms - which each build their own
  `DeviceInfo` - from drifting apart or pointing it back at the machine.

## [0.3.24] - 2026-09-09

### Fixed
- **A service call no longer goes to every machine on the account (#16).** Asking
  for one espresso on a two-machine account brewed one on *each* machine, and the
  code carried the admission as a comment rather than a fix. Two defects behind
  it: the three service handlers fanned every call out over the whole list, and
  they closed over a single config entry's coordinators while registering under
  global names - so with two entries the second registration replaced the first,
  and the first entry's machines could not be commanded at all.

  The three services now take a device target, resolved at call time across every
  config entry. The target is **optional on purpose**: with one machine set up it
  is used, so no existing automation breaks. With several and no target given, the
  call is refused with an error naming the machines, rather than sent to all of
  them - the one outcome that cannot be undone once the cups are full. Explicit
  fan-out is still available by naming several devices in one call.

  `send_raw_command` is targeted the same way and stays reachable; it remains the
  field-instrumentation escape hatch the reachability preflight never refuses.

  Areas and entities work as targets too, not only devices. Declaring `target:`
  in `services.yaml` makes Home Assistant offer all of them in the picker and
  pass the whole target block into the call data - so accepting only `device_id`
  would have rejected `area_id` with a raw `extra keys not allowed` before any
  handler ran, on a target the integration's own UI had just offered.

  **Breaking, and only for accounts with more than one machine:** an automation
  calling one of these services with no target now raises instead of brewing.
  That was the bug - it used to brew everywhere - but it is a behaviour change,
  and the fix is to add a target to those automations. Single-machine setups,
  which is nearly all of them, are untouched.

### Changed
- **`async_send_to_all` is now `async_send_to_each`.** It is handed the machines
  a call resolved to, not every machine there is; the old name described the
  behaviour that was just removed, and a reader skimming the handlers would have
  concluded the fan-out was still there.
- **The services are removed when the last account is deleted, not when the last
  entry unloads.** A reload unloads too, and the entry is still listed at that
  moment, so unload cannot tell a reload from a deletion. Removing there meant a
  reload whose setup then failed - `ConfigEntryNotReady` on a cloud 5xx or an
  auth flap, both routine here - left the services missing for the whole retry
  backoff, with automations failing on "Service not found".

## [0.3.23] - 2026-09-09

### Fixed

- **A dropped connection no longer reads as every button being pressed.** One
  Ayla 504 took the whole platform unavailable; 30 s later the next poll
  succeeded and the buttons returned to `unknown`. The logbook drew that as
  every button on the machine being pressed in the same second, because it
  labels *every* state change of a `button` entity "Pressed" - there is no
  other word for the domain (frontend `src/data/logbook.ts`,
  `STATE_ACTION_MESSAGES`). Nothing was sent to the machine, but a `state`
  trigger watching a button did fire, so an automation keyed on one could act
  on a cloud hiccup.

  Buttons no longer follow the coordinator's availability. A button has no state
  of its own to lose - its state is the timestamp of the last press - so taking
  it unavailable bought nothing and cost the false entry. Whether a command can
  actually reach the machine was never this flag's job: the coordinator
  preflight still refuses to write to a machine the cloud reports Offline, and
  raises an error the user sees. Connection health remains on the Connection and
  Machine Status sensors, which is where it is readable.

- **One Ayla `504` no longer marks every entity unavailable - and no longer
  invents a full sweep of beverage presses.** `async_get_properties` and
  `async_get_devices` did a bare `session.get()` + `await resp.json()` with no
  status check, so a gateway error carrying a `text/plain` body surfaced as an
  unretryable `aiohttp.ContentTypeError`. The retry helper already existed and
  already handled `{429, 502, 503, 504}` correctly - reading the body as text
  *before* parsing - but its docstring said "Eletta session paths only" and the
  two hot polling paths bypassed it. They now go through it.

  This matters far more than a single failed poll suggests.
  `CoordinatorEntity.available` is just `coordinator.last_update_success`, so
  one `UpdateFailed` takes **every** entity of the device to `unavailable` and
  the next poll writes them all back. Home Assistant's logbook renders **both**
  edges of a `button` as "Pressed", because a button's state *is* its last-press
  timestamp - so a single hiccup fabricates a complete list of beverages
  "brewed", on a machine whose lifetime counters never moved. The numeric
  counters flap too, but the logbook drops sensors carrying a unit, which is
  exactly why the artifact looks button-specific and therefore believable.

  Observed on an ECAM610.55: ten such blips in seven days, every one lasting
  exactly one poll interval.

### Added
- `TRANSIENT_FAILURE_TOLERANCE` (3): behind the HTTP retry, the coordinator now
  keeps serving the last good snapshot for up to three consecutive failed polls
  before letting entities go unavailable. Never silent - each tolerated poll
  logs a warning, so a genuine outage is visible from the first failure rather
  than only after two minutes. The first refresh is never tolerated: with no
  previous data there is nothing to serve, and setup must still fail with
  `ConfigEntryNotReady`.

  `async_set_property_value` is **deliberately left un-retried**. It is the
  command channel; a blind POST retry there could brew two coffees. It already
  checks `resp.status` before parsing, so it raises a clean `CloudError`.

- **Machine Status no longer reports a value the machine stopped publishing.**
  Polling proves the *integration* is alive, never that the *data* is. Because
  the machine only publishes its monitor blob when prompted (#14), a machine
  whose cloud link has wedged keeps `connection_status: Online`, keeps every
  entity available, keeps every poll succeeding - and keeps Machine Status
  reporting whatever it last said, for days.

  Observed on the reference PrimaDonna Soul: the module answered ICMP, the
  router saw it on the network, Ayla reported it connected - and of its **311
  datapoints the only two written in 44 hours were the two the integration
  writes itself**. Machine Status read a confident `standby` throughout. The
  automations keyed on it never fired, and nothing anywhere said why.

  Ayla timestamps every datapoint with `data_updated_at`. The integration
  received it on every poll and discarded it. It is now kept, and past
  `MONITOR_MAX_AGE` (6 polling intervals) Machine Status reports `unknown`
  instead of asserting a fossil. Staleness **fails open**: with no timestamp
  from the cloud there is no evidence of silence, and inventing it would be its
  own kind of lie.

### Added
- **`Status Last Published`** (diagnostic, timestamp): when the machine last
  published its status, as opposed to when the integration last read it. This is
  the one value that separates "the machine is resting" from "the machine has
  gone quiet" - Machine Status looks identical either way. Worth an alert.

## [0.3.22] - 2026-09-09

### Fixed
- **Every Ayla call is now bounded by a 30 s timeout, and a timeout is now
  retried like any other transient failure.** The session comes from Home
  Assistant, which inherits aiohttp's 300 s default - not unbounded, but far too
  long here: a poll makes three calls, so a stalled cloud could hold the
  integration for a quarter of an hour with nothing surfaced, while the monitor
  keepalive queued behind it every 15 s. 30 s brings the worst case to about 90 s.

  The half that mattered more than the number: `TimeoutError` is **not** an
  `aiohttp.ClientError` (`ServerTimeoutError` is, but only covers the connect
  phase), so a total timeout would have escaped the retry loop entirely and
  reached callers built to expect `CloudError`. It is caught where the retry
  logic already lives, so a timeout now retries and degrades like a 504.

  Nothing observed in the field prompted this - hardening a path whose traffic
  profile changed by two orders of magnitude in 0.3.21.

- **The `a8f0` priority lists were parsed one byte short, and the correction
  that renamed them rested on that mistake.** Two rounds on the same three
  frames, so both are worth recording.

  0.3.20 called these lists the machine's menu and concluded that three of the
  buttons shipped for the reference machine were fiction. The machine's owner
  disproved it by looking at the machine: Doppio+ is on its screen and has a
  lifetime counter well into the hundreds, yet the parser placed it in no list.
  Hence the rename to `in_priority_list` / `priority_lists` /
  `priority_position`, and the rule that membership proves nothing either way.

  That rule stands. Its stated evidence does not. The payload is
  `<profile> <bevid...>` with **no header byte**, and the parser read the ids
  from `payload[2:]`, eating each list's first entry. Decoding the raw frames:
  every list is 19 entries, not 18, and all ten (five profiles, two dumps)
  carry one identical set of ids. The reported "contents move between dumps"
  was the off-by-one; what actually differs is the order, by two adjacent
  transpositions on three profiles - a most-recently-used ordering. The
  bean-system drink was reported as absent from every list while the machine
  puts it **first on all five**.

  Membership still is not an existence test, and now for a reason that survives
  checking: `0x19`, `0x1a` and `0x1b` each have a factory descriptor, a recipe
  on every profile and a lifetime counter, and appear in no list at all.

  No entity or datapoint changes - nothing consumes these fields yet, which is
  the only reason two wrong readings cost documentation rather than hidden
  buttons. The tests that pinned the artefact have been replaced by ones that
  fail if the first entry is ever dropped again, including the one-entry list
  that the old `_MIN_PAYLOAD` of 2 would have parsed as empty.

## [0.3.21] - 2026-09-05

### Fixed
- **PrimaDonna Soul: Machine Status no longer freezes (#14).** The Soul publishes
  `d302_monitor` only while an app session is written to `device_connected`, and
  the integration wrote that once, during `async_setup_entry`. Once the session
  lapsed the machine stopped publishing and the sensor held its last value - five
  days, on the reporting machine, while it was in daily use. Nothing looked wrong:
  the coordinator polled every 30 s with `success: True`, `connection_status`
  stayed `Online`, and counters kept updating, because the machine *does* push
  those unprompted. The coordinator now rewrites the session on a timer for
  profiles that need it (`keeps_monitor_session`), which makes the machine
  republish its status. A failed keepalive is logged and swallowed - it costs one
  stale poll and must not fail the update.

  The keepalive interval is the sensor's **resolution**, not just a timeout guard:
  the Soul was measured never to publish a status change on its own. It is set to
  **half** the poll interval, and must stay strictly below it - equal to the poll
  period, the `now - last < INTERVAL` guard rejects the very poll it rides on
  (the stamp lands a few hundred ms in, so the next poll arrives a hair under one
  interval later). That skipped roughly every other cycle: successive writes were
  measured at +61 / +30 / +31 / +60 s, silently halving the resolution.

  Note for other models: the Soul's `device_connected` takes a **plain unix
  timestamp**, unlike ECAM's `app_device_connected`, which takes
  `base64(timestamp + signed_app_id)`. The payload is per profile for that reason.

  Two things were added on review before this shipped:

  - **A failing keepalive is now loud.** It used to swallow every error into
    DEBUG *and* advance its own rate-limit clock before the attempt, which
    together reproduced the very bug it fixes - green polls, frozen status,
    nothing to say why - plus a full interval of guaranteed silence after each
    failure. The first failure and the recovery are warnings, the repeats are
    debug, the clock advances only on a write that landed, and one INFO on
    arming names the property and the cadence so the traffic is identifiable.
  - **Unrecognised machines do not get the keepalive.** The payload is a bare
    unix timestamp, confirmed on `DL-millcore` and nowhere else - the Eletta
    family takes a different shape entirely - so writing it every 15 s into the
    property the official app uses for its own session is not a guess worth
    making on hardware nobody has tested. A new `GenericSoulProfile` takes the
    unknown-model fallback: same command dialect, which does generalise, without
    the keepalive, which does not.

- **Correction to a claim shipped in 0.3.20: the `a8f0` lists are not the
  machine's menu.** The release notes said the reference machine "actually
  offers" 18 drinks and that three of the buttons shipped for it were therefore
  fiction. That reading was wrong, and the machine's owner is what disproved it:
  he can see Doppio+ on the machine's own screen, and its lifetime counter reads
  **823 brews** - yet it appears in none of the five lists in one dump and in
  only two of them in another.

  What the lists actually are: a per-profile ordered *short list* of fixed size.
  Every profile holds exactly 18 entries in every dump, and the contents move -
  between two dumps of the same machine, profiles 1, 4 and 5 dropped Doppio+ and
  picked up the bean-system drink, while 2 and 3 kept Doppio+ and never had the
  bean system. Fixed size with moving contents is a carousel, not a capability
  list.

  So `on_menu` is now `in_priority_list`, `menu` is `priority_lists`,
  `menu_position` is `priority_position`, and the docstrings say plainly that
  membership proves nothing in either direction. No entity or datapoint changes:
  nothing consumed these fields yet, which is the only reason the wrong reading
  cost documentation rather than hidden buttons. A test pins the drift between
  the two dumps so the convenient interpretation cannot come back.

  > Superseded by 0.3.22: the "contents move between dumps" evidence in this
  > entry was a parser off-by-one. The conclusion - membership proves nothing -
  > still holds, for a different reason. This text is kept as what 0.3.21
  > actually shipped.
### Changed
- **`_slot_is_defined` no longer checks the `0xff` intensity marker.** A slot
  that dispenses nothing has not been programmed, and that was already the whole
  test: every unprogrammed slot on the reference machine reads zero for coffee,
  milk and water, so the marker decided nothing. Removing it also removes a
  claim about what `0xff` means that no machine has had to confirm - and were a
  slot ever to carry a real volume alongside it, "it pours something, so it is
  programmed" is the answer we would want anyway. Found by mutating the guard
  and watching the suite stay green.

### Added
- **A second test fixture: the same reference machine, read whole**
  (`tests/fixtures/soul_recipes_full.json`), straight off the running
  integration on v0.3.20. The truncation
  was never the machine's doing - it came from the dump script, and it was
  hiding exactly the data worth having: 20 of the 28 factory descriptors carry
  their min/default/max ranges past that cut. Readable parameter schemas go from
  **8 to 27**.

  The parser met these bytes for the first time here, having been written
  against the truncated dump, and read all 137 blobs with **137/137 checksums
  valid, nothing truncated, nothing left over by the TLV grammar**.

  What that unlocks: **nothing about this machine is unknown any more**. Whether
  a drink has been customised stops being a shrug - espresso reads 48 ml on
  three of five profiles against a factory default of 40, so `off_default` now
  says so instead of `None`, while doppio sits exactly on its factory 120 ml.
  Both directions are pinned. Because the dump now selects by blob family, the
  fixture also reaches what the old `_rec_` name filter never did: the six
  saved-recipe slots (read as unprogrammed from the machine's own values, not
  guessed) and the bean-system drink `0xc8`, which no hardcoded beverage list
  has ever carried and which turns out to declare coffee 30/40/60 ml.

  The truncated fixture is kept alongside it, and not out of sentiment: 31 of
  its blobs are cut, which is a real shape the parser has to survive.

  Neither needs anonymisation, and tests enforce that rather than trusting it.
  The dump renders recipe families only - no serial, no settings PIN, no monitor
  blob - and redacts the user-entered text of the three name families, which is
  why those blobs are absent rather than scrubbed.

## [0.3.20] - 2026-09-04

The machine has been publishing its own beverage catalogue all along, in the
properties this integration already polls every 30 seconds. Nothing here creates
or removes an entity yet - it reads what is there, proves it intact, and stops
the integration throwing away data it needs.

The counters it exposes were also telling two lies, now corrected.

### Added

- **The machine's own beverage catalogue is now parsed** (`catalog.py`). Every
  recipe datapoint is a self-describing blob, `d0 <len> <family> [<profile>]
  <bevid> <TLV...> <crc16>`, carrying the same CRC16 AUG-CCITT the command
  builder already uses - so it can be *proved* intact before anything is derived
  from it. Measured on the reference PrimaDonna Soul (312 properties): 194 blobs,
  163 complete, **163/163 checksums valid**, and one TLV rule (tags `0x01`,
  `0x09`, `0x0f` are 16-bit, everything else 8-bit) consumes **140/140** recipe
  payloads with zero leftover bytes.

  What the machine turns out to publish: each profile's ordered short list of 18
  entries (**see the Unreleased correction above - this is a selection, not the
  set of drinks the machine can make**); the current quantity of every parameter
  of every drink on every profile; the **editable min/default/max ranges** from
  the factory descriptors (hot water 20/250/420 ml, hot milk 50/360/1080); the
  six saved-recipe slots and the bean-system drink, none of which the hardcoded
  beverage list has ever had; and the user-entered names.

  It is read-only for now and costs no new request - roughly 4 ms of parsing,
  behind a fingerprint so it only re-runs when a recipe actually changes.

- **`total_other_beverages` (`d702_tot_bev_other`)**, which was not exposed at
  all. Without it the four buckets can never be reconciled against the machine's
  own lifetime total.
- **Counters for beverage ids 24, 25 and 26** - `total_cortado`,
  `total_long_black`, `total_mug_to_go` (`d727_id24_cortado`,
  `d728_id25_long_black`, `d729_id26_travel_mug`). These three drinks had buttons
  in `BEVERAGES` and counters on the machine, but no sensor; every other id from
  1 to 27 had one.

### Fixed

- **A drink you saved on the machine could never be learned.** `learnable_
  beverage_id` accepted only the 21 hardcoded ids, so pressing "Perso 1" (ids
  `0xe6`-`0xeb`) or a bean-system drink (`0xc8`) in the official app had its
  captured frame **discarded in silence** - and on a learn-and-replay model that
  frame is the only way the integration could ever reproduce that drink. The gate
  now also accepts the ids the machine itself declares. The checksum rule is
  unchanged: a corrupt frame is still never learned.
- **The recipe dump missed exactly the recipes worth dumping.** It selected
  properties by the substring `_rec_`, which on the reference machine caught 137
  datapoints and skipped all 30 saved-recipe blobs, all 5 bean-system recipes and
  `d022_beansystem_1`. It now selects by blob family, so the diagnostic surfaces
  all 194 - and it no longer depends on property names, which differ per model
  (`d039_1_rec_espresso` on the Soul, `d059_rec_1_espresso` on the Eletta, with
  the numbers shifted by 20 for the same drink).

- **`Total Beverages` was not the total, and `Total Water` had nothing to do
  with water.** The `d700_tot_bev_b` / `d701_tot_bev_bw` / `d703_tot_bev_w`
  suffixes are **b**lack / **b**lack+**w**hite / **w**hite, not
  "beverages" / "milk drinks" / "water". Verified by arithmetic against a live
  PrimaDonna Soul rather than by reading the names:

  | datapoint | was labelled | actually | proof on the reference machine |
  |---|---|---|---|
  | `d700_tot_bev_b` | Total Beverages | black drinks only | espresso 4 + coffee 4633 + doppio 1 = **4638 exact** |
  | `d703_tot_bev_w` | Total Water | milk-only drinks | hot_milk **24 = 24 exact** |
  | `d701_tot_bev_bw` | Total Milk Drinks | coffee + milk | 248 |

  So `Total Beverages` under-reported that machine's lifetime by ~6 %: the real
  figure is `4638 + 248 + 24 + 7 = 4917`.

  `entity_id`s are deliberately **unchanged** - `sensor.…_total_water` keeps its
  slug while displaying "Total Milk-Only Beverages". Renaming would break every
  existing history, statistic and automation for no functional gain.

### Changed

- Documented, and pinned with a test, that `COUNTER_SENSORS` matches datapoints
  by **exact full name**. d-numbers are not stable across models: the six
  `mug`/`iced`/`cold brew` entries name numbers that on a PrimaDonna Soul carry
  `d731_pregr_coff_cnt`, `d732_taste_b_bw`, `d735_b_water_qty`,
  `d736_bw_coff_water_qty`, `d737_bw_milk_time_qty` and
  `d738_espressi_water_qty`. Exact matching is the only reason none of them is
  published under a confident, wrong label.

### Security

- **The recipe dump no longer publishes the machine's serial number.** The
  machine wraps its serial (`d270`), its settings PIN (`d280`), the monitor blob
  and the command-response channel in the *same* `0xd0` envelope as its recipes,
  so selecting on that prefix alone would have put a serial in every bug report -
  and the README asks users to paste this block into public GitHub issues. Only
  the six catalogue families are rendered now, and the user-entered text of the
  three name families (profile names are first names) is replaced by a byte
  count. The old `_rec_` filter never reached any of them.

### Notes

- Nothing derived here is asserted beyond what the bytes support. A blob that
  fails any gate is *unreadable*, never *absent*; a TLV walk with a leftover byte
  is refused whole rather than half-parsed; `off_default` is `None` - not `False`
  - wherever the factory descriptor is truncated, and cross-profile disagreement
  is reported separately as the weaker signal it is.
- `tests/fixtures/soul_properties.json` is a real 312-property dump, anonymised:
  the serial, the Wi-Fi MAC (three plain integers - a scan that only reads the
  base64 strings walks straight past it) and every user-entered name were
  overwritten, with checksums recomputed. `fixtures/anonymise_dump.py` reproduces
  it and a test fails the day the fixture is refreshed without re-anonymising.

## [0.3.19] - 2026-08-22

Everything here comes from one field diagnosis on the reference PrimaDonna Soul:
the machine had been off the network for ten days, and **the integration showed
no sign of it**. The wake button kept writing a perfectly valid frame that the
cloud accepted with `200 OK` and never delivered.

### Fixed
- **Commands sent to an unreachable machine are now refused, loudly.** Ayla
  accepts a datapoint write for an offline machine and returns `200`/`201`, so
  every wake, standby and beverage command was silently dropped - no toast, no
  error, nothing in the log. Those paths now check the cloud's
  `connection_status` first and raise a translated error naming the machine.
  The guard is deliberately narrow:
  - only an explicit `Offline` blocks - an unknown or unexpected status still
    goes through;
  - a machine merely in **standby stays online**, so waking it is unaffected;
  - a status older than three polling intervals **stops blocking**, because it
    only refreshes on a successful poll and a cloud outage would otherwise
    freeze it and keep blaming the machine long after it came back;
  - `send_raw_command` is **never** refused. It is the field-instrumentation
    escape hatch and has to keep working precisely when the integration's own
    idea of the machine's state is what is wrong. It warns instead.
- **`Last Connected` told the truth about the wrong thing.** It exposed the
  `data_updated_at` of the `device_connected` datapoint - an application-level
  ping that goes stale while the machine keeps talking to the cloud (two months
  out of date on the reference machine, which the cloud knew had connected ten
  days earlier), and which on cloud-session models is written by this
  integration itself. It now reports the cloud's own `connected_at`, i.e. when
  the machine established its current connection - read it next to
  `Connection Status`, not as a last-heard-from. No fallback: an unknown state
  beats a plausible wrong date.
- **`Machine Status` was permanently `unknown` on several Soul builds** (`#14`,
  thanks `@MarcFu`, `@AKWillows`, `@hoogjoe`). The monitor datapoint was
  hard-wired to `d302_monitor_machine`, but ECAM610.55 and ECAM612.55 publish
  `d302_monitor`. It is now resolved from a candidate list, like every other
  channel here, and the candidates are weighed on **every** poll: a candidate
  only wins if its blob actually decodes, so neither an always-null datapoint
  nor a stale one can lock the poll onto a name that never yields a status, and
  a machine that moves to the other datapoint after a firmware update is
  followed without a restart. The existing parser decodes those blobs unchanged;
  only the name was wrong.
- **A service call no longer stops at the first failing machine.** Services
  address every machine of the config entry; one failure - unreachable, an Ayla
  `5xx`, an expired token - used to abort the loop before the others were tried.
  Every coordinator is now attempted and the first error is re-raised afterwards.

### Changed
- On cloud-session machines (Eletta Explore family) that publish their monitor
  on `d302_monitor`, `Machine Status` starts working - and with it the
  deep-standby nudge that gates on it, which had been silently dead there. Those
  machines now get the usual session-refresh frame before a wake when they
  report standby, exactly as the ones that already resolved a monitor did.
- Minimum Home Assistant version declared to HACS raised from `2024.1.0` to
  `2024.8.0`. The declared floor was already fiction: translated exceptions need
  2024.2+, and the action metadata moved to `strings.json` in 0.3.18 needs
  2024.8+.

### Known limitations
- A refused command still advances the button entity's "last pressed"
  timestamp: Home Assistant stamps it before awaiting the press handler. The
  error toast and the log line are what tell you it did not go through.
- Services are registered per config entry under the same names, so with two
  De'Longhi accounts the last entry registered wins. Per-device targeting is the
  real fix (`#24`).
- On a cloud-session machine with a cold session the write happens after the
  handshake (up to `CONNECT_CONFIRM_TIMEOUT`); reachability is re-checked at
  that point, but an error raised there lands in the log, not in the UI.

## [0.3.18] - 2026-08-20

### Added
- **Complete Czech localization** (`#19`, `#22`, thanks `@kasiom`): config flow,
  actions, entity names and every enum state. `Connection Status` and
  `Machine Status` are now proper `SensorDeviceClass.ENUM` sensors with declared
  options, and action names/descriptions moved from `services.yaml` to
  `strings.json` where modern Home Assistant expects them, with a translated
  beverage selector.
- **German translation** (`#25`, thanks `@MarcFu`): translation-only, complete
  config flow and entity tree.
- **French, Russian and German translations completed** to full parity with
  `strings.json` (they were 78 of 128 keys: no enum states, no action metadata,
  no beverage selector - those would have fallen back to English). The French
  tree is also accented now; it had been ASCII-only.
- **CI runs the test suite** (`#21`, `#23`, thanks `@kasiom`): pytest with
  coverage on Python 3.12 and 3.13, Ruff lint and import order, every GitHub
  Action pinned to a SHA, job timeouts, least-privilege `permissions`, and
  Dependabot for actions and pip.

### Changed
- **BREAKING for statistics** - `Water Total Quantity` and `Water Filter
  Quantity` now report **litres** instead of a unitless count. De'Longhi
  machines publish these counters in millilitres (confirmed against De'Longhi's
  own statistics sheet, which is denominated in litres), and Home Assistant's
  water device class
  works in litres. Existing installations have long-term statistics recorded
  without a unit, so Home Assistant will raise a "units changed" repair for
  these two entities; accepting it keeps history consistent with the new unit.
  Values drop by a factor of 1000 in graphs - `387213` now reads `387.213 L`.
  Both keep `TOTAL_INCREASING`: they are lifetime meters, and a filter change
  resetting `d555` is exactly what that state class absorbs.
- The conversion is declared in `COUNTER_MEASUREMENTS` (const.py) next to
  `COUNTER_SENSORS`, not branched on entity keys inside the sensor platform, so
  a machine that publishes the same measurement under another datapoint is
  supported by extending that row - no entity code involved.
- The translation parity test now covers **every** language file found in
  `translations/`, discovered dynamically, and derives the expected machine
  statuses and beverage options from `const.py`. A new language, machine status
  or beverage now fails the suite until it is translated; previously only `en`
  and `cs` were checked, which is how `fr`/`ru`/`de` had drifted 50 keys behind.

## [0.3.17] - 2026-08-19

### Fixed
- **Eletta Explore ignored every command** (`#15`, reported and verified live by
  `DouglasPavanPy` on a 450.65.S). The cloud session was registered with a fixed
  made-up id (`INTEGRATION_CLOUD_APP_ID = 0xC0FFEE11`, identical for every user
  and every machine). Ayla accepted it, `app_id` confirmed it, commands returned
  HTTP 200/201 with a valid CRC - and the machine did nothing, silently. An ECAM
  only executes commands from a session registered with **its own 4-byte device
  signature**, the value it appends to every frame it exchanges with the
  official app. That signature is now read from any learned frame and used as
  the session id (and as the wake/standby session tail); the constant remains
  only as a fallback until a frame has been learned. Because learned frames are
  persisted, a clean restart with the official app closed uses the right id
  immediately. This also explains the old "it works right after using the
  official app, then stops" behaviour: the app's session was mislabelled as
  foreign, adopted transiently, then reverted to the broken constant.
- **Beverages whose recipe does not end with `01 0a` could never be learned**
  (`#15`). That 2-byte trailer was treated as an Eletta dialect marker, but it
  is recipe data and varies per drink (Coffee `0x02` ends with `01 06`), so its
  frame was decoded as a Soul frame and dropped by the learning gate - the
  button then logged "trigger this drink once from the official app" forever,
  even though the frame had been captured and was valid. The dialect is now
  decided by the frame shape, and a captured frame is learned whenever it is a
  beverage with a valid CRC and a known beverage id. Frames matching what this
  integration would emit itself are still ignored, so a best-effort fallback
  echoed back on the wire is never mistaken for the app's bytes.

### Changed
- The `Cloud Session app_id` diagnostic compares against the coordinator's own
  session id and exposes `session_id_source` (`device_signature` /
  `default_constant`).
- Cloud-session confirmation now waits for the id actually POSTed, so learning a
  frame mid-connect cannot leave a command waiting for an id never registered.

### Notes
- The PrimaDonna Soul (`DL-millcore`) is untouched: it holds no cloud session and
  learns no frame, so its session id stays the constant and its command bytes are
  unchanged. Covered by regression tests.

## [0.3.16] - 2026-06-22

### Added
- Russian translations (`translations/ru.json`). Credit: `TischenkoArseny` (#12).

## [0.3.15] - 2026-06-18

### Added
- **Eletta maintenance binary sensors**: water tank empty, waste container full,
  decalcification needed, filter change needed (`device_class: problem`), plus
  MonitorV2 `switches`/`alarms` parsing surfaced as attributes on Machine Status.
  Gated on the ECAM cloud-session profile, so the Soul is unaffected.
  Credit: `TischenkoArseny` (#9).

## [0.3.14] - 2026-06-17

### Added
- **Eletta Explore (450.65.G) counter sensors** mapped from the real Ayla
  datapoint dump contributed in #7 (`kasiom`): iced beverages, cold brew,
  hot/cold mug drinks, espresso/coffee/long/doppio/americano per-drink totals,
  total descales (`d552`), total water quantity (`d553`), filters used
  (`d554`), filtered-water quantity (`d555`), and more. Each sensor is only
  created when its datapoint is present on the device, so the PrimaDonna Soul
  is unaffected (absent datapoints are skipped, no orphan "unknown" entities).
- **Czech localisation** (`translations/cs.json`) and full **French** entity
  names (`translations/fr.json`), contributed/expanded from #7.

### Fixed
- **JSON-aggregated counters** (`#7`): newer models (Eletta Explore) publish
  some counters (e.g. `d735_iced_bev`, `d738_cold_brew_bev`) as a JSON blob of
  per-recipe sub-counts rather than a plain integer, which left the sensor
  `unknown`. The counter sensor now detects a `{...}` value, sums the integer
  sub-values for the sensor state, and exposes the full breakdown in
  `extra_state_attributes`. Plain-integer counters (Soul) are unchanged.
- **`Last Connected` showing raw base64** (`#7`): on models where
  `app_device_connected`/`device_connected` carries a session blob, the sensor
  no longer renders the unparseable value. It now uses the property's
  `data_updated_at` timestamp with `device_class: timestamp`.

### Changed
- Entity names migrated to Home Assistant translation keys
  (`_attr_translation_key`) for sensors and buttons, with matching
  `strings.json` + `en.json`/`fr.json`/`cs.json` entries (HA best practice).
  Entity ids (unique_ids) are unchanged, so existing dashboards/automations
  keep working. Credit: `kasiom` (#7).

### Notes
- Issue #10 (counter sensors frozen on the PrimaDonna Soul) is a separate,
  cloud-sync limitation - not addressed by the JSON parsing above. The Ayla
  property `value` only refreshes when the machine pushes a datapoint (during a
  session sync); the Soul deliberately does not hold a cloud session while
  idle, so an idle-polled counter can stay frozen. Under investigation.

## [0.3.12] - 2026-06-07

### Added
- **Cloud session management for ECAM models** (PR #6 by @TischenkoArseny, following the DlghIoT `connect()` logic). Before commands on Eletta-style models, the integration registers a cloud app session by writing `timestamp + app_id` to `app_device_connected`. This targets the deep-standby problem in #1 (machine stops reacting to cloud commands until the official app "nudges" it). **Eletta-only** (`uses_cloud_session` profile flag): the PrimaDonna Soul path is byte-for-byte unchanged. Command frames are NOT modified - learned replay stays verbatim; the session id (`0xC0FFEE11`, DlghIoT convention) is used only for the session property write. Cold connect runs in a background task (POST + 4 s settle) so button presses return immediately; a warm session (4 min cache) sends directly.

### Changed (maintainer hardening on top of PR #6)
- Commands pressed while a cold connect is in progress are now **queued** behind the connect lock instead of dropped.
- Adopting the official app's session id is now **transient**: the integration never refreshes a foreign session in the background, and reverts to its own id as soon as the machine reports the session released.
- Tests for the session helpers (`normalize_signed_app_id`, `integration_app_id_to_bytes`, profile gating).

## [0.3.11] - 2026-06-07

### Added
- **"Machine Status" sensor** - the machine's operational state (standby, waking_up, ready, rinsing, dispensing_hot_water, ...) decoded from the `d302_monitor_machine` monitor blob it already publishes, with progress/action/accessory as attributes. Contributed by @TischenkoArseny (cherry-picked from PR #5), derived from the DlghIoT client by Matthieu Guerquin-Kern (framagit.org/mattgk/dlghiot). Parsing is defensive: a blob that doesn't decode on a given model yields an unknown state with the parse error as attribute, and can never break the data update.

### Changed
- `start/stop` service handlers and buttons now use the `ACTION_START`/`ACTION_STOP` constants; the raw-command service goes through a proper `coordinator.async_send_raw` (also from PR #5).

## [0.3.10] - 2026-06-07

### Added
- **Standby button - power the machine off remotely.** The power family (`0x84 0x0f`) has a standby payload (params `01 01`, CRC `0x0041`) first reported on an Eletta Explore by @TischenkoArseny (#1) and **validated live on the reference PrimaDonna Soul** (the machine powers off exactly as with the physical button). The official app exposes no power-off control, so the frame is always synthesized. On learn-and-replay models (Eletta) the per-device signature is appended from any already-learned frame (e.g. the wake frame); until one is learned, a best-effort unsigned frame is sent with a clear log message.

## [0.3.9] - 2026-06-07

### Fixed
- **Wake learning can no longer be overwritten by session-refresh packets.** The official app emits `0x84 0x0f` frames that are not a power-on (e.g. params `03 02`, seen in issue #1 captures); the sniffer used to learn *any* power-family frame as the wake frame, so such a packet could silently replace the learned power-on frame and break the Wake button. Only frames with the real wake params (`02 01`) are now learned (`is_wake_power_frame` guard), and a non-wake frame persisted by an earlier version is discarded at load with a clear log message asking to power the machine on once from the app to re-learn. Thanks @TischenkoArseny for spotting the overwrite path.

## [0.3.8] - 2026-06-07

### Changed
- **Per-model behaviour extracted into model profiles** (`model_profiles.py`). All model-specific differences (synthesize vs learn-and-replay, command property, beverage/wake command building) now live in one small class per machine family (`SoulProfile`, `ElettaProfile`) instead of `if is_eletta` branches scattered across the coordinator. Adding first-class support for a new model is now a single new class. No behaviour change. Unknown models default to the universal learn-and-replay path. See the README "Adding a new machine model" section.

## [0.3.7] - 2026-06-06

### Added
- **Diagnostic button "Dump Recipe Datapoints"** (read-only). Logs the recipe definitions the machine already reports (`d059_rec_1_*` …) plus the active profile, decoded to hex, between clear `BEGIN`/`END` markers. Sends nothing to the machine. This is the data needed to confirm whether a stored recipe maps to the beverage command's variable recipe block - the path to drop the one-time "trigger the drink from the app" learning step (zero-touch).

## [0.3.6] - 2026-06-06

### Fixed
- **Wake / power-on now works on Eletta Explore.** The synthesized wake frame was being ignored: the official app appends a 4-byte **device signature** after the timestamp (e.g. `00 d3 2f 8c`) that the built frame lacked - which is also why verbatim beverage replay already worked but a synthesized wake did not. The integration now **learns and replays the app's power-on frame** verbatim (fresh timestamp only), exactly like beverages. Power the machine on once from the official app so Home Assistant captures it; the learned wake frame is persisted across restarts. The Soul (`DL-millcore`) wake is unchanged.

## [0.3.5] - 2026-06-06

### Added
- **Learned Eletta frames now persist across Home Assistant restarts.** The per-beverage app frames captured for `oem_model=DL-striker-cb` are saved to disk (HA `Store`, debounced) and restored at setup, so you no longer have to re-trigger every drink from the official app after each restart - the integration teaches itself once and remembers.

## [0.3.4] - 2026-06-06

### Added
- **Eletta Explore (`oem_model=DL-striker-cb`) beverage support via recipe replay.** Captured app frames (issue #1) proved the Eletta beverage frame is *not* the Soul's fixed 13-byte frame: it carries a **variable-length recipe block** (quantity in ml, intensity, milk all encoded inline) terminated by a `01 0a` trailer before the CRC. The CRC itself is unchanged (CRC16/AUG-CCITT) - it validates once the frame is parsed at the right length. The integration learns the exact recipe bytes the official Coffee Link app sends for each beverage (from the existing command sniffer) and **replays** them, so quantity/intensity/milk are reproduced faithfully. New `build_eletta_beverage_command`, gated by model (`is_eletta`); the PrimaDonna Soul path is untouched.

### Fixed
- `decode_command` now parses the beverage frame using its self-describing length byte, so it correctly handles **both** the fixed Soul frame and the variable-length Eletta frame (previously it read Soul-fixed offsets, which made captured Eletta frames show `crc_valid: false` and a truncated `params`). The diagnostic sensor now reports `style` (soul/eletta) and the full `recipe` block, and Eletta frames show `crc_valid: true`.

### Notes
- Until a beverage has been brewed once from the official app (so its bytes can be captured), pressing that beverage in Home Assistant logs a warning and sends a best-effort Soul frame. Reading the machine's stored recipe datapoints to remove this one-time step is the next step.

## [0.3.3] - 2026-06-05

### Fixed
- Command sniffer: Ayla returns string datapoints wrapped in whitespace (a real captured app wake came back as `...\n`). The trailing newline made `base64.b64decode(validate=True)` reject the frame, so the `Last Captured Command` sensor showed only `origin`/`captured_at` with no decoded fields, and could mis-attribute the integration's own echoed command as `app`. Values are now normalised (whitespace stripped) before attribution and decoding.

## [0.3.2] - 2026-06-05

### Added
- **Command sniffer (diagnostic).** The coordinator now watches the binary command channel (`data_request` / `app_data_request`) and the response channel each poll. When a command is written by the **official Coffee Link app** (i.e. one this integration did not send), its exact bytes are captured, decoded, and logged (`CAPTURED app->machine command ...`).
- New diagnostic sensor **Last Captured Command**: its state is the captured base64 frame; attributes decode it (family, beverage, action, recipe params, CRC validity, timestamp) and include **`matches_integration`** - whether the app's structural bytes (payload + CRC, timestamp ignored) equal what this integration would generate. This is the ground-truth needed to debug models where commands return HTTP 200 but the machine stays silent (e.g. Eletta Explore).
- `decode_command` / `summarize_decoded` helpers in `command_builder` (pure, fully unit-tested).

### Notes
- Passive feature: no extra API calls (properties are already polled), and no change to command encoding - safe for the reference PrimaDonna Soul.

## [0.3.1] - 2026-06-03

### Fixed
- Sensors stuck on `unknown` for Eletta Explore (`oem_model=DL-striker-cb`): counter property names now resolve from a per-model candidate list (e.g. `d700_tot_bev_b` on Soul vs `d701_tot_bev_b` on Eletta), same approach as the v0.3.0 command-property detection.
- `Last Connected` now resolves `device_connected` / `app_device_connected` via the candidate list (the previous one-off fallback is removed).

### Changed
- Counter/info sensors whose property is absent on the device are no longer created, instead of appearing permanently `unknown` (e.g. Total Milk Drinks / Total Water / Descale Status on Eletta).
- Counter parsing is more robust (handles int and numeric strings); when a counter value is present but not a plain integer, the raw value and Ayla `base_type` are logged once so unknown encodings can be reported and supported.

## [0.3.0] - 2026-05-21

### Added
- Auto-detection of the binary command property at first refresh (`data_request` on PrimaDonna Soul / `app_data_request` on Eletta Explore), fixing `HTTP 404` on `set_property` for non-Soul models.

## [0.2.0] - 2026-04-22

### Added
- `Wake` button to bring the machine out of standby (cmd family `0x84 0x0f`).

## [0.1.0] - 2026-04-22

Initial release.

### Added
- Cloud authentication chain: Gigya (SAP Customer Data Cloud) login + HMAC-SHA1 signed JWT + Ayla Networks SSO.
- 22 beverage buttons (Espresso, Cappuccino, Latte Macchiato, Hot Water, Tea, etc.) + generic Stop.
- 16 sensors for lifetime counters, descale status, water hardness, connection status, software version.
- Services: `start_beverage`, `stop_beverage`, `send_raw_command` (advanced).
- English + French translations for the config flow.

### Technical
- Reverse-engineered command format: `0x0d <len> <family> <action> <params> <crc16> <unix_ts>`.
- CRC16 AUG-CCITT (poly `0x1021`, init `0x1D0F`) over pre-CRC bytes, big-endian.
- Beverage family: `0x83 0xf0`. Power/wake family: `0x84 0x0f`.
- Tested on PrimaDonna Soul ECAM 612.55.SB.

### Known limitations
- Coffee Link mobile app must be closed for the machine to accept cloud-routed commands (LAN mode takes priority with a 30s keep-alive).
- Default recipe parameters are the captured Hot Water values; some beverages may need per-drink tuned params.
- No power-off command captured yet.
