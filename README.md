# MoLight: Smart virtual light control for Home Assistant

A [HACS](https://hacs.xyz) custom integration that provides composable virtual entities for lighting automation: wrap your real sensors and lights in them, pick what each one references from the UI, and get occupancy-, daylight-, and schedule-aware lighting without writing a single automation.

Writing these automations by hand is tedious, and the complexity grows fast once you account for real-world behavior: sensors that stay on for different lengths of time after the last motion, sensors that are good at *triggering* occupancy but not *maintaining* it (or vice versa), schedules that mix fixed times with sun events, Home Assistant restarts, and sources that drop to `unavailable` at the worst moment. MoLight handles all of that in a small set of virtual entities.

**The virtual entities** (each is its own config entry, so create as many as you like):

| Entity | What it does |
|---|---|
| [Virtual Occupancy Sensor](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-occupancy-sensor) | Wraps one motion/presence sensor; estimates when the person *actually left* |
| [Virtual Combined Occupancy Sensor](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-combined-occupancy-sensor) | Merges several occupancy sensors: trigger sensors start occupancy, maintain sensors only extend it |
| [Virtual Illuminance Sensor](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-illuminance-sensor) | Turns a lux sensor's reading into a steady bright/dark signal, with optional hysteresis so it doesn't flap around the threshold |
| [Virtual Schedule Sensor](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-schedule-sensor) | Reusable schedule from a time and/or sun-event window (overnight windows and sun offsets included) or another binary sensor or Schedule helper, optionally inverted |
| [Virtual Combined Schedule Sensor](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-combined-schedule-sensor) | Combines schedules with any/all logic, optionally inverted, e.g. a morning and an evening window for one lamp |
| [Virtual Light](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-light) | Controls N real lights with an occupancy/illuminance/schedule-aware state machine |
| [Virtual Scheduled Light](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-scheduled-light) | Uses a complete set of Virtual Light settings inside a schedule and another outside it, optionally staying at a standby brightness |
| [Virtual Light Preset](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-light-preset) | A complete set of a light's settings: the light switches to it, and back to its own settings, with one pick |
| [Virtual Remote](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-remote) | Binds remote-control buttons (Pico, Bilresa, and others) to remote actions on lights, with no automations |

Each of these, except a Virtual Light Preset, is a *virtual entity*: it stands in front of real devices (sensors, lights, remote buttons) and works from them. The two light types are both *virtual lights*: a *regular* Virtual Light uses one set of settings, and a Virtual Scheduled Light uses different settings inside and outside a schedule.

**Highlights** (everything below is covered by the test suite):

- Lights turn off a configurable time after the person *actually left*: turn-off timers anchor to each sensor's occupancy timeout, not the moment it happens to clear (see [Virtual Occupancy Sensor](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-occupancy-sensor)).
- Occupancy adopts manually turned-on lights, so they still turn off after the room empties, but false detections (a fly, a heat blip) are classified: a light that only a blip lit goes off after a short false-detection off delay, and a light the user turned on is never cut short (see [State machine](https://github.com/jharris4/molight/blob/main/REFERENCE.md#state-machine)).
- A light's own [maintain occupancy sensor](https://github.com/jharris4/molight/blob/main/REFERENCE.md#maintain-occupancy-sensor), such as an over-sensitive mmWave sensor, holds a lit room while someone sits still but never turns it on, however the light was lit, even manually.
- Turn-ons can be gated on [darkness](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-illuminance-sensor) and/or a [schedule window](https://github.com/jharris4/molight/blob/main/REFERENCE.md#schedule-modes); going bright can force lights off (or not, for lux sensors that can see the virtual light's member lights).
- A schedule can own a light or gate it (see [Schedule modes](https://github.com/jharris4/molight/blob/main/REFERENCE.md#schedule-modes)). **Follow** gives porch-light behavior (on at schedule window start, off at window end) while respecting manual changes mid-window; the three **Gate** modes let motion and the door turn the light on only inside the window, and differ in what the window's end does to a light that is still on.
- A [Virtual Scheduled Light](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-scheduled-light) switches between two settings sets inside and outside a schedule, optionally staying at a low [standby](https://github.com/jharris4/molight/blob/main/REFERENCE.md#standby) brightness instead of turning off.
- A [Virtual Light Preset](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-light-preset) lets a light change jobs for a season, such as an outdoor light that becomes a holiday decoration, and go back to its own settings afterwards, by hand or from an automation.
- A [door sensor](https://github.com/jharris4/molight/blob/main/REFERENCE.md#door-sensor) lights a pantry, closet or garage when the door opens, or holds it while the door stands open. A garage door opener or driveway gate works as the door too.
- [Turn-on and turn-off triggers](https://github.com/jharris4/molight/blob/main/REFERENCE.md#triggers) let anything Home Assistant can trigger on turn a light on or off: unlocking the back door lights the porch at night, gated and lit like motion, and locking it turns the light off.
- A light whose own system turns it on from occupancy, such as a Lutron Caséta occupancy group, keeps that faster turn-on while MoLight runs the rest (see [Occupancy turn-on by the light's own system](https://github.com/jharris4/molight/blob/main/REFERENCE.md#occupancy-turn-on-by-the-lights-own-system)).
- Automatic turn-ons can carry their own [brightness, color and transition](https://github.com/jharris4/molight/blob/main/REFERENCE.md#brightness-color-and-transitions), and can apply a preset through a `select` entity first, such as a WLED preset or playlist, either fixed or read from an `input_select` helper at each turn-on (see [Turn-on selection](https://github.com/jharris4/molight/blob/main/REFERENCE.md#turn-on-selection)). The virtual light offers brightness, color and transitions only when its real lights can, and forwards a `transition` you pass on a service call.
- Optional [off warning sequence](https://github.com/jharris4/molight/blob/main/REFERENCE.md#off-warning-sequence): blink, dim or recolor the lights before an automatic turn-off, with time to re-trigger them, instead of sudden darkness.
- The `molight.extend_timer` action adds time to a running turn-off timer, and keeps the light in an occupied room on at least that long, for a dashboard button or a voice command that keeps the lights on 30 minutes longer (see [Extending the timer](https://github.com/jharris4/molight/blob/main/REFERENCE.md#extending-the-timer)).
- Every virtual light gets a companion **Auto-off switch**, and any on/off entity (guest mode, movie night) can be a **keep-on entity** that suspends automatic turn-offs (see [Holding auto-off](https://github.com/jharris4/molight/blob/main/REFERENCE.md#holding-auto-off)). A virtual light can also [control other virtual lights](https://github.com/jharris4/molight/blob/main/REFERENCE.md#wrapping-another-virtual-light).
- Every virtual light and occupancy sensor gets a companion **Events entity** saying what it last did and why: an on or off and its reason, an effect or warn stage with the seconds left, a blocked turn-on, a physical dim, a false detection. A spoken off warning or a "why did it turn off" notification is one Event received trigger on it (see [Events](https://github.com/jharris4/molight/blob/main/REFERENCE.md#events)).
- Every virtual light, sensor, schedule and remote has its own [device](https://github.com/jharris4/molight/blob/main/REFERENCE.md#devices), so its entities are on one page and share its area and name.
- [Restarts and `unavailable` sources](https://github.com/jharris4/molight/blob/main/REFERENCE.md#restarts-and-unavailability) are handled everywhere: missed follow-mode and Virtual Scheduled Light boundaries are applied exactly once, a sensor that is briefly `unavailable` is never misread as a state change, and a dead motion or door sensor can't hold lights on forever. A follow-mode light can also [match its schedule after a restart](https://github.com/jharris4/molight/blob/main/REFERENCE.md#schedule-modes): turned on when found off inside its schedule window, or off when found on outside it.
- [Virtual Remotes](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-remote) replace hand-written button automations: map single/double clicks of any remote whose buttons appear as `event` entities (IKEA Bilresa, Hue dimmer, Lutron Picos, and others; Hue buttons have single clicks only) to on/off/toggle/dim/preset actions, with single and double clicks resolved from the event types each button has.

## Installation

Requires Home Assistant **2026.1.0** or newer.

### HACS (recommended)

MoLight is available in the HACS default repository list.

1. In HACS, search for **MoLight** and install it.
2. Restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration** and search for **MoLight**.

### Manual

Copy `custom_components/molight/` into your Home Assistant config `custom_components/` directory and restart.

## Getting started

Everything is configured from the UI, with no YAML. Adding an entry (the first via **Add Integration → MoLight**, later ones via **Add entry** on the MoLight card) opens a menu with four ways to proceed:

- **Create a single entity**: pick a type and fill in its form.
- **Discover**: scan existing entities and bulk-create virtual ones, with one menu item per discoverable type (see [Bulk discovery](#bulk-discovery)).
- **Assign a sensor to several lights**: assign one sensor to many lights at once (see [Bulk assignment](#bulk-assignment)).
- **Convert virtual lights**: convert regular Virtual Lights whose [Schedule mode](https://github.com/jharris4/molight/blob/main/REFERENCE.md#schedule-modes) is a Gate mode to Virtual Scheduled Lights with separate inside- and outside-schedule settings, or convert Virtual Scheduled Lights back to regular Virtual Lights with one set of settings (see [Light conversion](#light-conversion)).

The usual order:

1. Create the MoLight **sensors** you want lights to react to (all optional): an occupancy sensor per real motion/presence sensor, a combined sensor to merge several, an illuminance sensor, a schedule sensor. When you create an occupancy sensor, take care to set its **occupancy timeout** to match the real sensor's own hold time. Everything downstream depends on it, and MoLight can't read it for you (see [the note in the reference](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-occupancy-sensor)).
2. Create a **Virtual Light** per room or light group, with the real `light` entities as its member lights, referencing any of the sensors from step 1. Use a **Virtual Scheduled Light** instead when every setting may differ inside and outside a schedule. A virtual light with no sensors is still useful: it turns its lights off on a timer. Leave the turn-off timeout blank for a light that should stay on until turned off manually, by a false detection or by a schedule window end (see [No turn-off timeout](https://github.com/jharris4/molight/blob/main/REFERENCE.md#no-turn-off-timeout)).
3. Optionally create a **Virtual Remote** entry per remote to drive lights from its buttons (see [Virtual Remote](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-remote)).
4. Use the virtual light in dashboards and voice assistants instead of the real lights.

Order matters only in that a virtual entity must exist before another can reference it. Sensors are reusable: one occupancy or illuminance sensor can serve many lights. Every entry can be edited later via its **Configure** button, or deleted independently.

### A typical first setup

The simplest useful setup is a hallway with one motion sensor, where the light turns off a bit after you leave. It takes two entries, each created via **Add entry → Create a single entity**. Fields not listed keep their defaults, and the sensor's last two fields sit in its collapsed **Advanced** section.

**1. Virtual Occupancy Sensor**: wraps the real motion sensor

```text
Name:                 Hallway Occupancy        # → binary_sensor.hallway_occupancy
Source sensor:        binary_sensor.hallway_motion
Occupancy timeout:    30      # my sensor holds "on" ~30s after last motion
False-detection grace: 5      # a single instantaneous blip = fly/heat, ignored
Clear after unavailable: 60   # if the sensor dies, don't hold lights forever
```

**2. Virtual Light**: controls the real light, references the sensor above

```text
Name:              Hallway                     # → light.hallway  (pin the Entity ID
Lights to control: light.hallway_real          #    field if it clashes with the real one)
Turn-off timeout:  60         # 60s after you actually left
Occupancy sensor:  binary_sensor.hallway_occupancy
```

Walk in → lights on. Room empties → 60s turn-off timer anchored to when you *actually left* (not when the sensor cleared) → off. Turn it on manually and it still turns off after the room empties, but a false blip never cuts short a manual on.

For more worked examples with the exact field values to enter, see [EXAMPLES.md](https://github.com/jharris4/molight/blob/main/EXAMPLES.md). It covers a plain turn-off timer, a single-sensor room, a living room with occupancy, maintain, illuminance, an off warning sequence and a turn-on selection, a porch light, home-only lighting from an inverted away-mode schedule, a night-only stairs light, a door-driven storage room light, a day/night hallway light, a Pico and a Bilresa remote, a bedside lamp on for a morning and an evening window, a porch light that stays at standby all night, an open-plan kitchen whose motion sensors merge into one occupancy signal, a living room the TV keeps lit, a porch light that the back door's lock turns on and off, and a driveway light that becomes a holiday decoration in December.

### Choosing the entity ID

Every entity except a Virtual Remote can be given an **Entity ID** when it is created. The field is optional and is the last one on the form that asks for the name (on a Virtual Scheduled Light, the first of its three forms). It is handy when you name virtual entities after the real ones they wrap and don't want Home Assistant's `_2` suffix behavior. (A remote entry's only entity is its Last Action sensor, whose entity ID derives from the name. A Virtual Light Preset has no entity.) On every form it sits in a collapsed **Advanced** section, which on the occupancy sensor form also holds less-common settings like the false-detection grace:

- **Leave it blank** to derive the entity ID from the name. If that entity ID is already taken, the flow warns you and offers to proceed (Home Assistant appends `_2`) or go back, prefilled, and set one yourself.
- **Type one** to pin it. A domain prefix is tolerated and stripped (`light.kitchen` → `kitchen`), the rest is slugified. A conflicting entity ID re-shows the form with an error. A virtual light's pinned entity ID also shapes its companions: `light.kitchen` → `switch.kitchen_auto_off`, `event.kitchen_events` and, if it offers a settings preset, `select.kitchen_settings_preset`.

The field only appears when creating. Renaming later works through each entry's **Configure** button (every Configure form has a **Name** field, and the entry title follows it), while the entity ID stays put (change that via Home Assistant's own entity settings). MoLight follows an entity ID changed there, of a virtual entity or of a real one it uses: see [Restarts and unavailability](https://github.com/jharris4/molight/blob/main/REFERENCE.md#restarts-and-unavailability).

### Bulk discovery

The three **Discover** actions scan your existing entities and create a virtual entity for each pick:

- **Discover occupancy sensors**: every `binary_sensor` with device class `occupancy`, `motion`, or `presence`.
- **Discover lux sensors**: every `sensor` with device class `illuminance`.
- **Discover lights**: every `light` entity.

Each starts with an optional discovery filter: pick **areas** and/or **labels** to narrow the scan (an entity matches through its own assignment or its device's; with both filters set, an entity must match an area *and* carry a label), and choose whether the checklist starts with everything **pre-selected** (bulk-add, the default) or empty (handy when you only want a few). Leave the filters blank to see everything.

The next form shows the checklist of matching entities. Only useful candidates appear: MoLight's own entities, disabled entities, anything already wrapped, and light groups that contain a virtual light are hidden, so re-running discovery later only offers what's new. In **Discover lights**, each pick becomes its own virtual light, so two picks that control the same light, such as a light and a light group that contains it, are rejected; a light group whose lights are already ticked starts unticked.

An optional **prefix**/**suffix** distinguishes the virtual entities from the real ones, applied verbatim to the source's friendly name (you control the spacing), and **Apply prefix/suffix to** chooses what gets it:

- **Entity ID** (default): only the entity ID gets the affix, as the slug of the composed name (`v_` on a sensor named "Hallway Motion" → `binary_sensor.v_hallway_motion`); the friendly name stays identical to the source.
- **Name**: the friendly name gets the affix, and the entity ID derives from the composed name.

A final form then lets you adjust the default settings applied to every pick; for discovered lights that includes the occupancy, illuminance and schedule sensors. Each created entity can still be edited individually afterwards via **Configure**.

- A pick that stopped being a candidate while the forms were open (wrapped from another tab, including by a Discover flow submitted at the same moment, disabled or deleted) is skipped, and the summary says how many.
- Discovery creates regular Virtual Lights; those whose Schedule mode is a Gate mode can then be converted through **Convert virtual lights**.

### Bulk assignment

**Assign a sensor to several lights** assigns one shared sensor to many regular Virtual Lights in a single pass. Pick the kind of sensor, the sensor, and how the lights should use it:

- **Occupancy**, with a **role**: *occupancy* (turns lights on and off) or *maintain* (only holds an already-on light on).
- **Illuminance**, with its **mode** (**Control** or **Gate only**).
- **Schedule**, with its **mode** (**Follow**, **Gate and turn off**, **Gate and switch state**, or **Gate and keep state**).

The final step lists your regular Virtual Lights with those that already reference that sensor **pre-selected**, so the checklist doubles as an audit of its references. The submitted set is authoritative: ticked lights get the reference and mode, unticked pre-selected lights have it removed, and the summary reports how many were newly assigned and how many had the reference removed (lights that already had the exact sensor and mode are left untouched and not counted).

Because occupancy feeds the turn-off timer, a light's turn-off timeout must be at least the occupancy timeout of its occupancy sensor (for a combined sensor, the largest of its constituents'; see [Virtual Light](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-light)). Lights that break that rule are skipped and named in the summary, so you can raise their timeouts and re-run.

Bulk assignment works on a light's own settings, also while it uses a [settings preset](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-light-preset). It currently applies only to regular Virtual Lights. Configure the sensors for a Virtual Scheduled Light in its outside- and inside-schedule settings instead.

### Light conversion

**Convert virtual lights** changes existing entries in place, preserving their config entry, entity IDs, history, dashboard references, Virtual Remote target lights, and other entity references. A **Configure** form of a light that was opened before its conversion can no longer be saved; open it again. A light that uses a [settings preset](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-light-preset) keeps using it: the conversion is of the light's own settings.

- **Regular Virtual Light → Virtual Scheduled Light**: available for regular Virtual Lights whose Schedule mode is one of the three Gate modes. Each light retains its own schedule. Its current settings become the inside-schedule settings; the outside-schedule settings keep the light's timing, brightness and color, warnings, turn-on selection, and keep-on entities but start without occupancy, maintain, illuminance, or door inputs and without turn-on triggers. The **Gate and turn off**, **Gate and switch state** and **Gate and keep state** modes map to the **Turn off**, **Switch state** and **Keep state** [**At schedule end** choices](https://github.com/jharris4/molight/blob/main/REFERENCE.md#virtual-scheduled-light). This creates a useful starting point rather than promising identical runtime behavior: add any automatic inputs you want outside the schedule afterward.
- **Virtual Scheduled Light → regular Virtual Light**: every Virtual Scheduled Light that still has a schedule can be converted. The inside-schedule settings become the regular Virtual Light's settings, the schedule stays, and Schedule mode is set to the matching **Gate and turn off**, **Gate and switch state** or **Gate and keep state**. The outside-schedule settings and any [standby](https://github.com/jharris4/molight/blob/main/REFERENCE.md#standby) settings are permanently discarded after an explicit confirmation warning.

Follow-mode regular Virtual Lights are not offered for conversion because their schedule directly owns the lights rather than selecting which settings are active.

### On a dashboard

A virtual light works in any light card. [MoLight Cards](https://github.com/jharris4/lovelace-molight), a separate and optional download, adds a row for an entities card and a feature for a tile card. Both show what the light is doing, with a live countdown, or why it last turned on or off, and can show a button that adds time to the light's timer:

<img src="https://raw.githubusercontent.com/jharris4/lovelace-molight/main/images/entity-row.png" width="404" alt="An entities card with five lights. Kitchen: Off in 12 min, 80%, with a +30m button. Reading Lamp: Occupied until 7:55 PM, 40%, with a +30m button. String Lights: On until 11:30 PM, 100%. Hallway: Auto-on. Garden: On at 8:00 PM.">

To build your own card instead, see the light's [attributes](https://github.com/jharris4/molight/blob/main/REFERENCE.md#attributes).

## Reference

[REFERENCE.md](https://github.com/jharris4/molight/blob/main/REFERENCE.md) describes every field, attribute and edge case of each entity, and ends with the design notes. [CONTRIBUTING.md](https://github.com/jharris4/molight/blob/main/CONTRIBUTING.md) covers the dev container, the tests and the release process.

## Troubleshooting

MoLight logs warnings and errors; only a turn-on selection warning repeated for the same problem drops to the debug log until a selection applies again (see [Turn-on selection](https://github.com/jharris4/molight/blob/main/REFERENCE.md#turn-on-selection)). A setting it cannot act on is raised as a **Repairs** issue (**Settings → System → Repairs**) when the entry loads, and logged as a warning:

- a Virtual Scheduled Light with no schedule;
- a combined schedule that includes itself;
- a Virtual Schedule Sensor saved with a window that never opens at the home location;
- a Virtual Schedule Sensor whose source group includes it (it goes `unavailable`);
- a Virtual Occupancy Sensor whose source group includes it (it stops reading the source);
- a virtual light whose member light group includes it, directly or through a light group inside it (it stops controlling that group);
- two virtual lights, saved before the form rejected it, that both control the same light (they fight over it);
- a keep-on entity saved before the form rejected it (it stays as it was);
- a turn-on or turn-off trigger that Home Assistant could not set up (the light's other triggers still work).

The issue clears when the entry is edited or deleted, and comes back if the problem is still there; the one about two virtual lights controlling one light clears as soon as either stops controlling it. What goes wrong at runtime is only logged: a warning for a turn-on selection it could not apply or a command that a real light's integration rejected (the virtual light then reports what its real lights show), and an error when discovery fails to create an entry.

Every entry offers **Download diagnostics** in its menu on the MoLight page. The file holds the entry's data and options, the state and attributes of every entity it created and of every entity it references (real lights, sensors, schedule, door, keep-on entities, the entities its triggers name, select and buttons), which other MoLight entries use its entities, and MoLight's open Repairs issues. Webhook IDs, coordinates and network addresses are redacted. Attach it to a bug report.

To see why a light did what it did, read these [attributes](https://github.com/jharris4/molight/blob/main/REFERENCE.md#attributes) in **Developer tools → States**:

- `molight_state` on the virtual light: its [state-machine](https://github.com/jharris4/molight/blob/main/REFERENCE.md#state-machine) state.
- `turned_on_by` on the virtual light: what turned it on this time.
- `turned_off_by` on the virtual light: what last turned it off.
- `last_on_physical`, `last_on_virtual`, `last_on_occupancy`, `last_on_illuminance`, `last_on_door` and `last_on_turn_on_trigger` on the virtual light: when each source last turned it on.
- `auto_off_held` on the virtual light: whether the Auto-off switch or a keep-on entity is holding automatic turn-offs.
- `schedule_window_start`, `bright_forced_off` with `bright_resume_until` and, on a Virtual Scheduled Light, `active_settings`: the follow-mode window marker, whether going bright forced the light off and until when going dark resumes it, and which settings are active.
- `latest_occupied_time`, `last_clear_false_detection` and `last_clear_unavailable` on an occupancy sensor: when the person was last seen, and whether the last clear was a false detection or an unavailable source.
- `resolved_schedules` on a Virtual Combined Schedule Sensor: the Virtual Schedule Sensors it was built from.
- `occupancy_sensor`, `schedule_sensor` and the other setup attributes on the virtual light, and `source_entity` or `trigger_sensors` on a sensor: what each is built from.
- A Virtual Remote's **Last Action** sensor: the last binding it ran, and the button and click that fired it.
- A virtual light's or occupancy sensor's **Events** entity: the last thing it did and why, which automations can also trigger on (see [Events](https://github.com/jharris4/molight/blob/main/REFERENCE.md#events)).
