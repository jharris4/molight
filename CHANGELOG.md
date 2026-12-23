# Changelog

All notable changes to MoLight are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> Entries for 1.5.0 and earlier were reconstructed from the commit history after
> the fact and are deliberately coarse: they summarize each release rather than
> enumerate it. Later entries are written as the work lands.

## [Unreleased]

## [2.3.0] - 2026-12-23

### Upgrade notes

- **Going back to 2.2.0** leaves each entity without its area and any name you gave
  it, both now on its device, until 2.3.0 is installed again. Lights run their own
  settings there, a preset's **Configure** fails, and saving a light's form drops its
  presets. A mirror schedule stays `off` there, or `on` if inverted.

### Added

- **Virtual Light Presets**: complete sets of settings that a light can switch to and
  back from, with one pick or from an automation, such as for holiday decorations.
  Choose them in the light's new **Settings presets** field.
- **More attributes for a dashboard** on a light: `schedule_state` and
  `schedule_next_change` (whether its schedule is on now, and when it next turns on or
  off), `turned_off_by` (what last turned the light off), `occupancy_turn_on` (what
  turns the light on for occupancy) and `settings_preset` (the preset the light uses).
- **`molight.extend_timer`**, an action that adds time to a light's running turn-off
  timer, or keeps the light in an occupied room on at least that long. The new
  `extended_until` attribute shows that end.
- **Schedule helpers as a schedule source**: a Virtual Schedule Sensor can mirror Home
  Assistant's Schedule helper, and shows when it next turns on or off.
- **A device for each light, sensor, schedule and remote**, which groups its entities
  and has their area. A new device starts in its real entity's area. The Auto-off
  switch and Events entity are left out of Home Assistant's generated dashboards and of
  actions aimed at an area. If you renamed one of those two or a Last Action sensor, a
  newer Home Assistant now shows the device's name in front.

## [2.2.0] - 2026-12-14

### Added

- **Turn-on and turn-off triggers** on a light, built in Home Assistant's trigger
  editor: a turn-on trigger is gated like the door, a turn-off trigger is a manual off.
- **Attributes for a dashboard**: on a light, `finishes_at` (when its turn-off timer
  finishes), `turned_on_by` and its sensors and modes; on a sensor, its sources.

### Fixed

- **A light back from `unavailable`**, such as a wrapped light after its settings are
  saved, no longer turns the other lights on; follow mode keeps a manual on or off.
- **A Virtual Scheduled Light kept on by a blank timeout** now turns off after
  the new settings' timeout when its schedule starts or ends.

## [2.1.0] - 2026-12-08

### Added

- **Standard button events from Home Assistant 2026.12**: Zigbee remotes on ZHA
  and other buttons with `single_press`, `press_end` or `multi_press` fire
  single and double clicks. ISY buttons are rejected for now.
- **Several turn-on selection entities**: list a WLED strip's preset and
  playlist selects together, and the option goes to the one that offers it.

## [2.0.0] - 2026-11-19

### Upgrade notes

- **Back up before upgrading.** A migrated entry does not load on 1.9.x, so
  going back to 1.9.x needs a Home Assistant backup taken before the upgrade.

### Added

- **Garage door openers and gates as the door sensor**: a door, garage or gate
  cover can now drive a virtual light, open in every state but closed.
- **Repairs and diagnostics**: a setting MoLight cannot act on, such as two
  virtual lights that control one light, is raised as a Repairs issue, and
  every entry offers a diagnostics download to attach to a bug report.
- **Events entity**: every virtual light and occupancy sensor gets a
  `<name> Events` entity recording what it last did and why, for a spoken off
  warning or a "why did it turn off" notification (see
  [Events](https://github.com/jharris4/molight/blob/main/REFERENCE.md#events)).
- **Turn on values on a Virtual Remote**: an optional brightness and color for
  the Turn on buttons, so a Pico's on button can go to 100% like a Caséta
  dimmer's. Blank keeps today's behavior.
- **A blank turn-off timeout means no timer**: clear the field and the light
  stays on until turned off manually, by a false detection or by a schedule
  window end, for decorative lights or a bedside lamp (see
  [No turn-off timeout](https://github.com/jharris4/molight/blob/main/REFERENCE.md#no-turn-off-timeout)).
- **Match the schedule after a restart**: a follow-mode light found off inside
  its schedule window, or on outside it, can be turned on or off at a restart.
- **Occupancy turn-on by the light's own system**: a light that its own
  system turns on from occupancy, such as a Lutron Caséta occupancy group, keeps that
  faster turn-on while MoLight runs the turn-off and the rest.

### Changed

- **Settings keys renamed** after their field labels, such as `turn_off_timeout`
  and `keep_on_entities`; every entry is migrated when it loads (see Upgrade
  notes).

### Deprecated

- **Schedule sensors**: the `next_transition` attribute is now `next_change`.
  The old name still works but will be removed in a later release; update any
  template that reads it.

### Fixed

- **Tuya scene switches**: their click and double click now bind; the long
  press no longer fires the single-click action.
- **Commands that a real light rejects**: a member whose integration raises no
  longer leaves the virtual light on over a dark room, or off over a lit one.

## [1.9.1] - 2026-11-05

### Added

- **Virtual Remote**: buttons using Home Assistant's standard button events
  (`press_start`), such as Lutron Caséta Picos and keypads on Home Assistant
  2026.11, fire single clicks.

### Fixed

- **Home Assistant 2026.11**: an entity ID change made one of MoLight's own
  entities disappear.

## [1.9.0] - 2026-10-06

This release adds **standby** for Virtual Scheduled Lights and makes sure each
light is controlled by only one virtual light. It also carries a large round of
fixes for restarts, changed entity IDs, deleted entities, slow turn-on selects,
long and colored fades, false detections, doors, illuminance, sun schedules and
Virtual Remote buttons.

### Upgrade notes

- **Existing entries keep working.** A light saved before the new checks
  under Changed is rejected only the next time its options are saved, and
  overlapping lights and invalid keep-on entities are named in a warning at
  load. The exception is a virtual light inside a light group that contains
  it: it never lit its bulbs, and it now stops controlling that group.
- **Schedule windows that pair a sun event with a fixed time** now follow
  Home Assistant's own sun and time conditions (REFERENCE.md, "Overnight
  windows"); *sunset → 21:00* was on almost all day in summer. A window from
  a sun event to a fixed time early the next day, such as *sunrise → 01:00*,
  is now always empty; invert *01:00 → sunrise* instead. The schedule form
  now rejects a window that never opens, and a schedule saved with one logs a
  warning.

### Added

- **Standby for Virtual Scheduled Lights**: the inside-schedule settings can
  stay at a low brightness and color instead of turning off. A dusk-to-dawn
  porch can glow at 1%, be raised to 100% when someone walks up, drop back to 1%
  once they leave, and turn off when the schedule ends.

### Changed

- **A light belongs to one virtual light.** The light forms and Discover
  lights reject a light that another virtual light already controls, on its own or
  through a light group. Two virtual lights commanding one light fight over
  it; add the virtual light that has it instead.
- Keep-on entities can no longer be the light itself, a light or group that
  shares its lights, or an entity that never reads `on`, such as a media
  player or a person.
- The integration's class on its Home Assistant page is now **Calculated**: it
  derives its entities from others rather than talking to a device.

### Fixed

- **Wrapped virtual lights**: what the wrapped light does by itself, such as
  its timer turning it off, is no longer taken for a physical change. It
  recorded a manual off that kept an occupied room dark on the next visit.
  The light form now explains this when another virtual light is added.
- **Restarts**: a virtual light reports the state it had until Home Assistant
  has finished starting, instead of flicking off and on, and a light turned
  off manually no longer comes back on after a restart.
- **Changed entity IDs, deleted or disabled entities**: changing an entity ID
  in Home Assistant is now followed; every entry that referenced it kept the former
  one and quietly stopped working. A deleted or disabled sensor, door or keep-on
  entity no longer keeps a light on.
- **Long and colored fades** are no longer taken for a physical change.
  These cancelled warnings, restarted the timer, or kept a light on
  indefinitely.
- **Slow turn-on selects** (such as WLED presets): a turn-on waits at most 10
  seconds for its select, and the virtual light reports `on` straight away,
  so two quick brightness-up clicks add up and a second toggle turns it off.
  A change made during the wait is no longer lost or overwritten.
- **Real lights coming back**: a real light that loads late or returns from
  `unavailable` as off while the virtual light is on is sent its settings
  again, instead of being recorded as a manual off.
- **False detections**: only a light that the false detection itself lit is
  turned off after the false-detection off delay; a blip after a genuine visit
  keeps that visit's timer.
- **Doors**: a door sensor in *Open & close* door mode that stays
  `unavailable` for 60 seconds, such as one with a dead battery, counts as
  closed instead of holding the light on until a restart.
- **Illuminance**: with the illuminance mode set to *Gate only*, a bright
  reading only stops an off light turning on. When the sensor saw the lamp, the light
  turned off over people still moving and came back once the room read dark.
  Going dark after going bright turned a light off brings it back for the rest
  of its timer.
- **Schedules**: changing a follow-mode light's schedule no longer turns it
  off. The sun-event window fix is under Upgrade notes.
- **Virtual Remote**: buttons from HomeKit controller, native Lutron, Shelly
  Gen2 and later, and Z-Wave scene controllers work. *Brightness up* and
  *Brightness down* during a warning step from the brightness before it.

## [1.8.0] - 2026-09-30

This release adds the **Virtual Combined Schedule Sensor**, so one light can
follow several schedules at once. It also carries a round of fixes for
schedules, sensors and lights going `unavailable` and coming back, for options
edited part way through a visit or a schedule window, and for slow bulbs
replying late.

### Upgrade notes

- **No existing entry stops working after upgrading.** A virtual light that
  refers to itself as a member or keep-on entity is now rejected, but only the
  next time its options are saved.

### Added

- **Virtual Combined Schedule Sensor**: combines Virtual Schedule Sensors with
  any/all logic, e.g. a bedside lamp on in the morning and again in the
  evening. Combined schedules nest, and can be inverted like any other
  schedule.

### Changed

- An all-day schedule in follow mode turns a manually-off light on again at
  each midnight, not just at the next restart or options edit.
- The forms reject an illuminance threshold of 0 and a discovered hysteresis
  at or above the threshold, and recheck a light's timeout against its
  sensors when the last page of a multi-page form is saved.

### Fixed

- A schedule or occupancy sensor that goes `unavailable` and comes back
  unchanged, including at startup and whenever its options are edited, is no
  longer read as a schedule window starting or ending, or as someone arriving
  or leaving; a light turned off manually stays off.
- Schedule window markers survive restarts, windows chained around the clock,
  sun offsets that push an end past midnight or before its start, and the
  spring-forward clock change.
- False detections: a combined sensor keeps its visit's genuine detection
  across a reload and inherits its constituents' `latest_occupied_time`, and a
  light turned on manually or by a door keeps its full timeout.
- A maintain occupancy sensor clearing or a door closing while a bright reading or a gate-mode
  schedule window blocks occupancy starts the turn-off timer instead of leaving the
  light on with no timer.
- Slow and chatty bulbs: late replies, mid-fade colors and clamped color
  temperatures are no longer read as physical changes, so a warning no longer
  restarts the timer. A dim right after a MoLight command that changed nothing
  is read as one.
- A follow-mode real light returning from `unavailable` is made to match its
  schedule instead of being read as a physical change.
- Turn-on selection: a missing target select is skipped with a warning, a
  turn-on with no brightness or color reports what the light came on at, and a
  turn-on waiting on a slow select is dropped when the light is turned off,
  its schedule ends or its entry is unloaded.
- Illuminance going dark resumes only an on-period that going bright cut short;
  the new `bright_forced_off` attribute carries this across a restart.
- Editing a light's options while its Auto-off switch is off no longer applies
  the turn-off it was holding; disabling the switch while off releases it.
- Options flows: a changed occupancy source times its visit from that sensor's
  own start, a changed turn-on selection entity drops the old fallback, an
  emptied checklist stays empty, and a stale **Configure** form can't
  overwrite a converted light.

## [1.7.0] - 2026-08-27

### Added

- The effect and warn stages accept a **white color temperature** as their
  color, not just an RGB color, so color-temperature-only bulbs can show a color
  during them too.

### Fixed

- A configured color can now be cleared: each RGB color / color temperature
  pair (auto-on, effect, warn, and the remote presets) gained a **Color
  mode** field whose **None** choice clears it. Previously a color that
  the chosen lights couldn't show could leave the form impossible to save.
  The field also chooses which of the pair applies; the "not both"
  errors now appear only when it is left blank.

## [1.6.0] - 2026-08-23

A release focused on scheduling: the new **Virtual Scheduled Light** switches
between two complete settings sets as a schedule window starts and ends, and
regular Virtual Lights gain two more schedule-end behaviors. Plus a round of
restart, occupancy, sensor and slow-bulb edge-case fixes.

MoLight is also now in the HACS default repository list, so installing it no
longer needs a custom repository.

### Upgrade notes

- **Existing schedule-gated lights behave exactly as before.** This release
  adds two more gate modes (see *Added*), so the original behavior now sits
  beside them under the label *Gate and turn off*; only the name is new.
- **No existing entry stops working after upgrading.** The stricter settings
  validation added to the config forms (see *Changed*) never runs at startup,
  so entries configured under earlier versions keep running as they are, but
  the next time one is edited, the form won't save until any newly rejected
  setting is corrected.

### Added

- **Virtual Scheduled Light**: a new entity type holding two complete Virtual
  Light settings sets, switched by a Virtual Schedule Sensor; **At schedule
  end** decides what the window's end does to a light that is still on.
- **Convert virtual lights**: convert a schedule-gated regular Virtual Light to a
  Virtual Scheduled Light, or back, in place, keeping entity IDs and history.
- **Turn-on selection**: drive a `select` entity (a preset, theme, or mode)
  whenever the light turns on; an option source entity can supply the
  option.
- **Binary sensor and inverted schedules**: a Virtual Schedule Sensor can
  mirror any existing binary sensor, and either definition can be inverted.
- **Two new schedule gate modes**: *Gate and switch state* and *Gate and keep
  state* choose what the window's end does to an already-on light.
- **Transition pass-through**: a `transition` in a virtual light's
  `turn_on`/`turn_off` is forwarded to the real lights.
- A `warning_active` attribute reporting a running off warning sequence,
  restored across restarts.
- Discovery now reports how many entries it actually created.

### Changed

- Light schedule pickers offer only MoLight schedule sensors.
- The forms reject settings that none of the chosen lights could apply (colors,
  transitions, brightness), an unreachable illuminance hysteresis, and settings
  on a disabled effect or warn stage.
- A Virtual Illuminance Sensor starts `unavailable` rather than asserting
  darkness before its source has ever reported.
- Every form field now carries a description; advanced sensor settings are
  collapsed by default.

### Fixed

- Slow and chatty bulbs: replies that arrive late, in parts (power first, then
  brightness or color), quantized, or as fade steps are recognized as MoLight's own
  echo, while a wall switch or dimmer used right after a MoLight command is no
  longer mistaken for one.
- Restarts: occupancy already in progress at startup is no longer misread as a
  false detection, and maintained occupancy carries across regardless of which
  entry loads first.
- Combined occupancy clears instead of holding forever when its last occupied
  constituent disappears, including when that constituent is deleted.
- A door or illuminance sensor that drops to unavailable and recovers unchanged
  no longer registers as a real change.
- A long-empty or never-lit room stays dark at dusk instead of turning on with
  nothing to resume.
- A physical dim during the off warning sequence restores the color the warning
  replaced.
- Schedules switch in the right order on the night the clocks change.
- Options flows: clearing a combined sensor's maintain sensors now sticks, a
  rename reloads the entry once instead of twice, and an entity ID with no
  usable characters is rejected instead of silently dropped.
- A member light deleted from Home Assistant outright no longer pins its
  virtual light on.

## [1.5.0] - 2026-07-28

### Added

- **Virtual Remote**: binds remote-control buttons to remote actions on lights with
  no hand-written automations. Single and double clicks of any remote whose buttons
  appear as `event` entities map to on/off/toggle/brightness-step/preset actions,
  with the single-vs-double vocabulary resolved per button from the event types
  it has.
- A diagnostic **Last Action** sensor per Virtual Remote, recording the last
  action executed with its source button, resolved click, raw event type and
  time.
- Double-click support for Lutron Caséta Picos via the separate
  [lutron-caseta-events](https://github.com/jharris4/lutron-caseta-events)
  integration.

### Changed

- Documentation emphasizes setting the occupancy timeout to match the real
  sensor's own hold time, which everything downstream depends on.

## [1.4.0] - 2026-07-12

### Added

- Color support for virtual lights, including auto-on, effect and warn
  colors.
- Door sensor support: with the door mode set to *Open & close*, a door can
  turn a light on and hold it.
- Area and label filters plus a select-all toggle as the first step of bulk
  discovery.
- [EXAMPLES.md](EXAMPLES.md), with worked end-to-end configurations.

### Changed

- Config and options flows are organized into collapsible sections, with
  defaults consolidated in one place.
- Virtual occupancy sources are restricted to `occupancy`, `motion` and
  `presence` device classes, and MoLight's own occupancy sensors are excluded as
  sources.
- Form input is preserved when a validation error re-shows a step.

### Fixed

- Combined occupancy sensors reject self-references, cycles, and a constituent
  holding both the trigger and maintain roles.

## [1.3.0] - 2026-07-05

### Added

- Per-field descriptions throughout the config and options flows.
- Discovery steps allow tweaking the defaults applied to the discovered entries.

### Changed

- README reworked to be cleaner and more concise, with the test instructions
  moved into it.

## [1.2.0] - 2026-07-05

### Added

- Off warning sequence before an automatic turn-off: blink or dim, with
  configurable effect and warn durations, instead of sudden darkness.
- Transition options for automatic turn-ons, automatic turn-offs and the effect
  and warn stages.
- Auto-on brightness; leaving it blank keeps the light's existing
  brightness.

### Changed

- A virtual light's maximum turn-off timeout is raised from 1 hour to 4 hours.
- A virtual light's brightness always tracks the real lights it controls.

## [1.1.0] - 2026-07-04

### Added

- Bulk discovery: create many virtual lights in one pass, with an optional name
  prefix and suffix.
- Bulk assignment: assign one sensor to several existing virtual lights at once.
- Entity ID overrides in the config flow's create steps.
- Apache-2.0 license, required by HACS.

### Fixed

- Deleting a virtual light config entry no longer errors.

## [1.0.0] - 2026-07-03

Initial release.

### Added

- **Virtual Occupancy Sensor**: wraps one real motion/presence sensor and
  estimates when the person actually left, with a configurable occupancy
  timeout, false-detection classification, and a clear-after-unavailable
  timeout.
- **Virtual Combined Occupancy Sensor**: merges several occupancy sensors with
  distinct trigger and maintain roles.
- **Virtual Illuminance Sensor**: turns a lux reading into a steady bright/dark
  signal, with hysteresis.
- **Virtual Schedule Sensor**: a reusable schedule from a fixed-time
  and/or sun-based window, with sun offsets.
- **Virtual Light**: controls N real lights from an occupancy-, illuminance- and
  schedule-aware state machine (including the illuminance Control and Gate only
  modes and schedule follow-vs-gate modes), with virtual brightness controls, an optional
  maintain occupancy sensor, and a companion Auto-off switch for holding
  automatic turn-offs.
- State restored across Home Assistant restarts throughout, including timestamps,
  with startup-specific handling for lights, occupancy and illuminance.
- HACS and hassfest validation, CI, and a brand icon.

[Unreleased]: https://github.com/jharris4/molight/compare/v2.3.0...HEAD
[2.3.0]: https://github.com/jharris4/molight/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/jharris4/molight/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/jharris4/molight/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/jharris4/molight/compare/v1.9.1...v2.0.0
[1.9.1]: https://github.com/jharris4/molight/compare/v1.9.0...v1.9.1
[1.9.0]: https://github.com/jharris4/molight/compare/v1.8.0...v1.9.0
[1.8.0]: https://github.com/jharris4/molight/compare/v1.7.0...v1.8.0
[1.7.0]: https://github.com/jharris4/molight/compare/v1.6.0...v1.7.0
[1.6.0]: https://github.com/jharris4/molight/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/jharris4/molight/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/jharris4/molight/compare/v1.3.0...v1.4.0
[1.3.0]: https://github.com/jharris4/molight/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/jharris4/molight/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/jharris4/molight/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/jharris4/molight/releases/tag/v1.0.0
