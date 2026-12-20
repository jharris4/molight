# MoLight entity reference

This reference lists every field, attribute and edge case of each virtual entity. To get started, see the [README](README.md); for worked setups, see [EXAMPLES.md](EXAMPLES.md).

Each entity type here, except the Virtual Light Preset, is a *virtual entity*: it stands in front of real devices and works from them. The sensors give the lights steady signals to act on: the [Virtual Occupancy Sensor](#virtual-occupancy-sensor) and [Virtual Combined Occupancy Sensor](#virtual-combined-occupancy-sensor) for occupancy, the [Virtual Illuminance Sensor](#virtual-illuminance-sensor) for daylight, and the [Virtual Schedule Sensor](#virtual-schedule-sensor) and [Virtual Combined Schedule Sensor](#virtual-combined-schedule-sensor) for schedules. The two light types are both *virtual lights*: a *regular* [Virtual Light](#virtual-light) uses one set of settings, and a [Virtual Scheduled Light](#virtual-scheduled-light) uses different settings inside and outside a schedule. A [Virtual Light Preset](#virtual-light-preset) has no entity: it holds settings that a virtual light can switch to. The [Virtual Remote](#virtual-remote) lets remote-control buttons drive lights.

## Virtual Occupancy Sensor

Wraps a single real binary sensor (motion, presence, or occupancy). `on` mirrors the source directly; the value the rest of the system runs on is the `latest_occupied_time` attribute, the best estimate of when the person actually left.

| Field | Description |
|---|---|
| **Source sensor** | The real `binary_sensor` to wrap (device class `occupancy`, `motion`, or `presence`). MoLight's own occupancy sensors are excluded; wrap the real sensor, or combine virtual ones with a [combined sensor](#virtual-combined-occupancy-sensor) |
| **Occupancy timeout** | Seconds. Default `120`, range 1 to 3600. The source's own hold time; **set this to match the real sensor** (see the note below). When it clears, `latest_occupied_time` is back-dated to `clear time - timeout` |
| **False-detection grace** | Seconds. `0` disables, default `3`, range 0 to 60. A visit whose on-duration is at most `timeout + grace` contained exactly one instantaneous detection: the sensor never re-triggered during its hold time, so it was almost certainly a fly/heat blip. Such visits don't advance `latest_occupied_time`, are counted in `false_detection_count`, and flag the clear via `last_clear_false_detection` so lights can turn off after their false-detection off delay |
| **Clear after unavailable** | Seconds. `0` disables, default `60`, range 0 to 3600. If the source goes `unavailable`/`unknown` while occupied, `latest_occupied_time` advances to the dropout moment immediately, and if the source is not back from `unavailable` after this many seconds the occupancy clears, flagged via `last_clear_unavailable`. Never classified as a false detection, since the room may still be occupied, so dependent lights run their turn-off timer. The source coming back from `unavailable` cancels the pending clear |

> [!IMPORTANT]
> **Set the occupancy timeout to match the real sensor's actual hold time.** MoLight can't read this from the source. It's a value you supply, and everything downstream depends on it: when MoLight decides the person *actually left*, the turn-off timer, and false-detection classification. Set it too high and a genuine visit can be misread as a false detection (`on_duration <= timeout + grace`), sending the lights off early after the false-detection off delay; set it wrong in either direction and turn-off timing drifts from reality.
>
> This value **has no effect on the source sensor**. It doesn't change the real sensor's hold time; it only tells MoLight what that hold time is. The two are not linked, so if you ever change the source sensor's hold time, update this to match by hand.

Details:

- **Restarts:** classification needs a real `last_on_time`. It survives restarts, but if motion began while Home Assistant was down there is nothing to restore (the source's `last_changed` is then just the restart moment), so the visit in progress at startup is deliberately left unclassified and takes the turn-off timer. A mid-run reload, where `last_changed` is genuine, still uses it.
- **Changing the source sensor** drops the old source's reading: the sensor reads the new source from its first valid reading, and a new source that is `unavailable` at the time does not keep it `on`.
- **A source computed from the sensor itself**, such as a group that contains it (directly, or through another group or a combined occupancy sensor), is rejected: it would hold the sensor `on` by its own state. If a group is edited to include the sensor later, the sensor raises a **Repairs** issue, stops reading the group and clears as for an `unavailable` source (at once when *Clear after unavailable* is disabled) until the group is corrected.

Attributes: `latest_occupied_time`, `occupancy_timeout`, `last_on_time`, `last_clear_false_detection`, `false_detection_count`, `last_clear_unavailable`, `source_entity` (the source sensor; not recorded).

A companion **`<name> Events` entity** fires `false_detection`, with `on_duration` (seconds the visit lasted), when a clear is flagged false (see [Events](#events)).

## Virtual Combined Occupancy Sensor

Combines multiple MoLight occupancy sensors into one. Constituents are usually Virtual Occupancy Sensors, but other combined sensors can be nested too; the flows reject self-references and cycles, and a sensor can't hold both roles at once.

| Field | Description |
|---|---|
| **Trigger sensors** | Any one going `on` starts occupancy |
| **Maintain sensors** *(optional)* | Extend occupancy once started, but cannot start it alone |

`latest_occupied_time` is the max across all constituents, so each constituent's occupancy timeout is respected. A combined visit during which no constituent advanced `latest_occupied_time` was made up entirely of false detections and is flagged/counted the same way as on a Virtual Occupancy Sensor.

If the last constituent still `on` drops out of the state machine (it goes `unavailable`, or the entity is deleted), occupancy clears immediately rather than holding forever. This is the combined-sensor counterpart of the Virtual Occupancy Sensor's *clear after unavailable* timeout. As there, the person is assumed present up to the dropout: `latest_occupied_time` advances to that moment so dependent lights run their turn-off timer, and the clear is never classified as a false detection.

Restarts, reloads and edits:

- **Existing history:** history that the constituents already carry when the combined sensor is created, or when a reload picks up a newly added constituent, is what the next visit is measured against.
- **A visit running through a restart or reload** keeps the detection it already contained, and a clear keeps its false-detection flag until the next one, unless the trigger or maintain sensors were edited.
- **A restored `on` with a maintain sensor:** after a restart, if the sensor's restored state was `on` and a *maintain* sensor is still occupied, occupancy is seeded `on`. This is the one exception to "maintain sensors never start occupancy", because the restored state is direct evidence it was already triggered before Home Assistant went down. A restored `on` that is still waiting for a maintain sensor to load is saved as waiting, so it is carried across even when Home Assistant restarts again before that sensor reports.
- **A constituent reloading:** editing a constituent's options unloads its entry and brings it back a moment later, so a constituent that was `on` when its entry unloaded keeps counting as `on` for up to 10 seconds, and occupancy clears only if it has not reported by then.

Attributes: `latest_occupied_time` (max across all constituents), `last_on_time` (when the visit started, by its trigger sensors; null when they did not see it start), `last_clear_false_detection`, `false_detection_count`, `trigger_sensors` and `maintain_sensors` (as configured: a combined occupancy sensor among them is listed, not replaced by its own sensors; neither is recorded).

A companion **`<name> Events` entity** fires `false_detection`, with `on_duration` (seconds the visit lasted, null when its start was not seen), when a clear is flagged false (see [Events](#events)).

## Virtual Illuminance Sensor

Wraps a single *lux sensor* (any real `sensor` with `device_class: illuminance`) and turns its reading into a steady bright/dark state. A light uses it through its **Illuminance sensor** field.

`on` = at or above the threshold (bright enough, no artificial lighting needed)
`off` = below the threshold (dark enough to warrant lighting)

| Field | Description |
|---|---|
| **Source sensor** | The lux sensor to read |
| **Threshold** | Lux. Default `10`, at most 100000. The lux level at which the sensor reports `on`. Must be above `0`, since dark means a reading below it |
| **Hysteresis** | Lux. `0` disables (the default), at most 10000. Becomes bright at `threshold + hysteresis`, dark below `threshold - hysteresis`; readings inside the band hold the current state, suppressing flapping when the light level hovers around the threshold. Must be smaller than the threshold: the form rejects a band whose dark edge would sit below `0 lx`, which no sensor can ever report, latching the state bright forever |

An unavailable or unparsable source (including `nan` and `inf`) holds the last known value, since a lux sensor going unavailable must not read as "it got dark". The state also survives restarts.

- **No reading yet:** until a reading has been parsed (or restored) the sensor is `unavailable` rather than `off`, so a source that has never reported doesn't assert darkness. Lights treat that as "not bright", and a light that the sensor had kept off reacts to it as to the room going dark. The first-ever reading is judged against the bare threshold rather than the hysteresis band, since there is no last known value yet for the band to preserve.
- **Source deleted or disabled**, on its own or along with its config entry: it can never report again, so its reading is dropped and the sensor is `unavailable`. That is judged once Home Assistant has started, so a source still loading at startup keeps the restored reading.
- **Source changed:** a last known value belongs to the source that it was read from. Choosing another **Source sensor** drops it, so the sensor is `unavailable` until the new source reports, and that reading is judged against the bare threshold too. Editing the threshold or hysteresis does not drop it, and nor does changing the source's entity ID.

Attributes: `source_entity` (the source sensor; not recorded). Home Assistant leaves an entity's attributes out while it is `unavailable`, so the sensor does not name its source until it has a reading. The entity carries `device_class: light`, so Home Assistant's UI shows it as "Light detected" / "No light".

## Virtual Schedule Sensor

A Virtual Schedule Sensor is a reusable schedule. The **Schedule definition** step offers two definitions:

- **Time window**: `on` while the current time is within a fixed-time and/or sun-based window. Its state changes are scheduled ahead (no polling) and happen exactly at each boundary. Overnight windows (e.g. 22:00 → 06:00) are supported; [which windows run overnight](#overnight-windows) is decided from the settings. The form accepts one window per entry; for several windows (say a morning and an evening), combine schedules with a [Virtual Combined Schedule Sensor](#virtual-combined-schedule-sensor).
- **Mirror**: copies the state of any existing `binary_sensor` or Schedule helper. This shows a helper, template, mode, or integration-provided sensor in MoLight's short schedule picker without exposing every binary sensor in every virtual light form. MoLight's own schedules are excluded as sources to prevent chains and cycles; combine them with a Virtual Combined Schedule Sensor instead. A source that is computed from the schedule itself, such as a binary sensor group that contains it, directly or through another group or a combined schedule, is rejected too; if a group is changed to contain it afterwards, the schedule goes `unavailable` and raises a **Repairs** issue until it is taken out again.

The **Mirror** definition has two fields:

| Field | Description |
|---|---|
| **Source entity** | The `binary_sensor` or Schedule helper whose on/off state defines the schedule. MoLight's own schedules are excluded |
| **Invert output** | `on` while the source is `off` |

**Invert output** is available for both definitions. A time-window schedule is then `on` outside its configured window; a mirror schedule is `on` while its source is `off`. An unknown, unavailable, or missing source makes the Virtual Schedule Sensor unavailable and is never inverted to `on`.

The form has a **Window start** and a **Window end** section; each edge is a fixed time, a sun event, or both:

| Field | Description |
|---|---|
| **Time** | Fixed local time for this edge |
| **Sun event** | Set the edge to **Sunset** or **Sunrise** either instead of the fixed time or alongside it |
| **Sun offset** | Minutes to shift the sun event; negative is before it (`-15` = 15 min before). Range -720 to 720. Needs a sun event on the same edge |
| **Time vs. sun** | When both are set, whichever this picks wins: **Latest of the two** (`latest`, the default) or **Earliest of the two** (`earliest`) |

e.g. *start at the later of 15 min before sunset and 21:00*.

Edge cases:

- **Time and sun either side of midnight:** the fixed time meant is the one nearest the sun event. *End at the later of 4 h after sunset and 00:00* ends at the midnight that follows the sunset.
- **Polar days:** where the sun event doesn't occur, the fixed time stands alone, and an edge with only a sun event gives no window that day. *sunrise → sunset* is `off` for the whole midnight sun and *sunset → sunrise* for the whole polar night (inverted, they are `on` throughout, as one window).
- **Clock changes:** a fixed time in the spring-forward gap fires an hour later on the clock (02:30 fires at 03:30), and the schedule window is skipped that night if that puts its start after its end. A fixed time in the repeated autumn hour fires at its first occurrence.
- **Changing Home Assistant's time zone or home location** re-checks the schedule at once on the new clock and sun times. A schedule that stays `on` through the change keeps its window, so a follow-mode light or a Virtual Scheduled Light sees no new window start. A schedule that the change turns `off` or `on` is a window end or start like any other: follow-mode lights turn off or on with it, and a gate closes or opens.

Attributes: `current_window_start` (identifies the schedule window, where overlapping windows count as one; used by follow-mode lights for restart catch-up; the literal `inverted` when an inverted schedule has no boundary to date it from), `next_change` (for a mirror schedule, only when its source is a Schedule helper: when the helper next turns `on` or `off`, with time blocks that meet, such as at midnight, counted as one; an edit to the helper that changes neither its state nor its next change shows in `next_change` only from the helper's next `on` or `off`; also under its deprecated old name `next_transition`, to be removed), `source_entity`, `inverted`.

**Source outages.** Mirror schedules preserve their effective state and window marker across a temporary source outage, and virtual lights do not treat that outage as a schedule boundary: gate modes block new automatic turn-ons while the schedule is unavailable but leave already-on lights alone, and follow mode waits for the next valid schedule state.

- As with any generic binary sensor, a complete off/on cycle that happens entirely while Home Assistant is stopped cannot be reconstructed reliably; when startup is ambiguous, the restored window marker is preserved rather than re-triggering follow mode.
- A schedule disabled or reloaded while Home Assistant keeps running still watches its source, so it comes back with a window the source started meanwhile.

### Overnight windows

Whether a schedule window runs past midnight is decided from how its edges are set, never from where the sun is on a given day:

- **Two fixed times**: overnight when the end is at or before the start (22:00 → 06:00). 00:00 → 00:00 is a full day.
- **A sun event on either edge**: overnight when an evening edge starts the window and a morning edge ends it (sunset → 02:00, 22:00 → sunrise, sunset → sunrise). Which edge is which:
  - Sunrise is a morning edge and sunset an evening one. A sun offset moves the edge with it: sunset + 8 h is a morning edge.
  - A fixed time is a morning edge before 12:00. An end at 12:00 still counts as morning, and an end at 00:00 is the end of the day, so sunrise → 00:00 runs until midnight.
  - An edge with both a time and a sun event sits where **Time vs. sun** puts it, taking sunrise as 06:00 and sunset as 18:00.
  - Morning and evening are read on Home Assistant's clock, so its time zone has to match the home location: on a UTC clock in Toronto the summer sun sets at about 01:00, and *sunset → 23:00* is empty all summer.
- **The same sun event on both edges**: overnight when the end's offset is not after the start's.

Any other window starts and ends on the same day, and is empty on a day its end comes before its start:

- *sunset → 21:00* is `on` from sunset until 21:00 while the sun sets before 21:00, and stays `off` on the summer days it sets later, the same as Home Assistant's own `after: sunset` and `before: "21:00"` conditions. *06:00 → sunrise* likewise stays `off` once the sun rises before 06:00.
- To run from a sun event into the same half of the next day (sunrise until 01:00), invert the opposite window (01:00 → sunrise).
- The form rejects a window that never opens on any day of the year at the home location, and a schedule saved with one before that check existed raises a **Repairs** issue and logs a warning when it loads.

## Virtual Combined Schedule Sensor

Combines MoLight schedules into one schedule that any light can use. Inputs can be Virtual Schedule Sensors of either definition or other Virtual Combined Schedule Sensors, so mixed logic nests, e.g. *(Morning **any** Evening) **all** Workday*. The flows reject a combined schedule that would include itself, directly or through another.

| Field | Description |
|---|---|
| **Schedules** | The schedules to combine (at least one). To use another binary sensor, such as a workday sensor, wrap it in a Virtual Schedule Sensor first |
| **Combine with** | **Any** (the default): `on` while at least one schedule is `on`. **All**: `on` only while every schedule is `on` |
| **Invert output** | `on` while the combination is `off`. This is also how to invert a combined schedule, since a mirror schedule can't take a MoLight one as its source |

Nested combined schedules are expanded down to the schedules they're built from: time-window schedules are read from their entry settings and mirror ones from their state. The result never depends on another combined schedule's state or on the order in which entities start up, and a sensor reached through two routes (two mirror schedules of one sensor, or the same schedule in two branches) is never seen half-updated. Editing any schedule underneath rebuilds the combination, and a change to Home Assistant's time zone or home location re-checks it at once, keeping the window of a combination that stays `on`.

Where one window ends as another begins, or windows overlap, the combination stays `on` with no brief `off` between them, and `current_window_start` is the start of the first of those windows, so a follow-mode light treats it as one window. Each window after an `off` is a new window, so a light turned off manually in the morning still comes on in the evening. Back-to-back days of one input merge too: an all-day (00:00 → 00:00) schedule is one window per day on its own, but one unbroken window inside a combination.

**Unavailable and deleted inputs.** An input that is `unavailable` makes the combination `unavailable` only when it could change the result: with **Any**, another input that is `on` keeps it `on`; with **All**, another that is `off` keeps it `off`. A disabled input counts as `unavailable` too, whether its entry or only its entity is disabled.

- **An outage is never a boundary**, as with mirror schedules: the window marker is kept unless an input is known to have been `off` since the window began, and while Home Assistant starts the restored state is held until inputs report.
- **Restarts:** a binary sensor input's history while Home Assistant was down is unknown, so if it could have kept the combination `on` through the downtime, a window that started meanwhile keeps the old marker rather than re-triggering follow mode. Time-window inputs alone are always caught up.
- **Every input deleted:** with no schedules left, the combination is `off`, inverted or not, and a combination that it is an input of treats it as deleted, so *not Daylight* does not turn `on` for good when Daylight's schedules are deleted.
- **One input of an All combination deleted:** the combination widens instead. *Evening **all** Workday* without Workday is `on` every evening, weekends included.

Attributes: `current_window_start` (the literal `always_on` for a window with no start), `next_change` (also under its deprecated old name `next_transition`, to be removed), `operator`, `inverted`, `resolved_schedules` (the Virtual Schedule Sensors it was built from, for tracing why it's `on`).

## Virtual Light

Controls N real lights with an occupancy-aware state machine.

A *manual* change is any change MoLight did not make itself: *virtual*, through this light's entity (a dashboard, a voice assistant, a Virtual Remote), or *physical*, on a real light by something other than MoLight (a wall switch, another automation, the light's own app).

The form keeps the name, the lights, the timeout and the settings presets at the top level and groups everything else into collapsible sections, listed here in form order. The **Option source entity** and **Fixed/fallback option** fields are on the second step that a turn-on selection entity opens; **Advanced** (collapsed) holds only the optional [Entity ID](README.md#choosing-the-entity-id) when creating.

At the top level:

| Field | Description |
|---|---|
| **Lights to control** | The `light` entities to control: usually real lights, but another virtual light works too (see [Wrapping another virtual light](#wrapping-another-virtual-light)). A `switch`, such as a smart plug or a wall switch, isn't offered: wrap it as a light with Home Assistant's *Switch as X* helper first. A light belongs to one virtual light, counting a light group as the lights it contains, so to control a light from a second virtual light, add the virtual light that has it. Deleting a member cleans up the reference like any other |
| **Turn-off timeout** | Seconds, range 1 to 14400 (4 h); a new light starts at `300`. Must be >= the occupancy timeout of the occupancy sensor and maintain occupancy sensor. Clear it for no timer (see [No turn-off timeout](#no-turn-off-timeout)) |
| **Settings presets** *(optional)* | Below the sections. The Virtual Light Presets that this light can switch to (see [Virtual Light Preset](#virtual-light-preset)) |

***Sensors & triggers*** (expanded):

| Field | Description |
|---|---|
| **Occupancy sensor** *(optional)* | A MoLight occupancy sensor: a Virtual Occupancy Sensor or a Virtual Combined Occupancy Sensor |
| **What turns the light on for occupancy** | Default **MoLight** (`molight`). **Its own system** (`own_system`): the light's own system (Lutron, Hue) turns it on from the same sensor, and MoLight runs everything else. **Its own system, then MoLight** (`own_system_then_molight`): as **Its own system**, and MoLight turns the light on when it is still off a second later (see [Occupancy turn-on by the light's own system](#occupancy-turn-on-by-the-lights-own-system)) |
| **Maintain occupancy sensor** *(optional)* | Keeps an already-on light on while occupied but never turns it on (see [Maintain occupancy sensor](#maintain-occupancy-sensor)) |
| **Illuminance sensor** *(optional)* | A MoLight Virtual Illuminance Sensor |
| **Illuminance mode** | Default **Control** (`control`): dark gates turn-ons AND going bright forces the lights off. **Gate only** (`gate_only`): dark gates only turning an off light on; bright never turns lights off, and occupancy and the door hold and re-trigger an on light whatever the reading. Use **Gate only** when the lux sensor can see the light's member lights, which would otherwise oscillate |
| **Schedule sensor** *(optional)* | A MoLight schedule: a Virtual Schedule Sensor or a Virtual Combined Schedule Sensor. The picker offers only MoLight schedules; a legacy non-schedule reference from before this narrowing stays selectable until changed |
| **Schedule mode** | Default **Follow** (`follow`): the window turns the lights on at its start and off at its end (porch lights). The three **Gate** modes let occupancy and the door turn the lights on inside the window only, and differ in what the window's end does to a light that is still on (see [Schedule modes](#schedule-modes)) |
| **Match the schedule after a restart** | Default **No** (`as_found`): a restart or reload leaves the light as found. **Inside its window** (`inside`) turns on a light found off inside its schedule window, **Outside its window** (`outside`) turns off one found on outside the window, and **Inside and outside its window** (`inside_and_outside`) does both (see [Schedule modes](#schedule-modes)). Follow mode only: the form rejects any other choice without a schedule in **Follow** mode, and a value left behind when the bulk schedule assignment switches a light's Schedule mode to a Gate mode does nothing; that light's form rejects the save until the choice is set back to **No** |
| **Door sensor** *(optional)* | A real door/contact binary sensor (`on` = open), or a cover with device class door, garage or gate (open until `closed`). Opening it turns the lights on, gated by darkness and a gate-mode schedule window exactly like occupancy (see [Door sensor](#door-sensor)) |
| **Door mode** | Default **On open** (`open`): opening turns the lights on with the turn-off timer; the door is otherwise ignored. **Open & close** (`open_close`): the lights stay on while the door is open and start the turn-off timer when it closes |
| **Keep-on entities** *(optional)* | Any entities with an on/off state. While any is `on`, auto-off is held (see [Holding auto-off](#holding-auto-off)). A media player, person or climate entity never reads `on`, so the picker leaves them out: wrap one in a template binary sensor. The light's own lights are rejected too, as is a light or any group that includes the light or shares one of its lights, since each is on whenever the light is |
| **Turn-on triggers** *(optional)* | Home Assistant triggers, built in the same editor as an automation's. When one fires, the lights turn on as for the door opening in **On open** mode: gated by darkness and a gate-mode schedule window, with the turn-off timer (see [Triggers](#triggers)) |
| **Turn-off triggers** *(optional)* | Home Assistant triggers, built the same way. When one fires, a light that is on turns off as a manual off does, over the auto-off transition (see [Triggers](#triggers)) |

***Turn-on & turn-off behavior*** (collapsed):

| Field | Description |
|---|---|
| **False-detection off delay** | Seconds. Default `5`, range 0 to 300. When occupancy clears flagged as a false detection, lights that were lit *by that visit* turn off after this short delay instead of the turn-off timer, or after the turn-off timeout if that is shorter. A blip during an earlier visit's timer keeps that timer. Lights turned on manually are never affected, nor is a light that was physically dimmed, recolored or turned on, or whose door was opened or turn-on trigger fired, after that visit lit it |
| **Auto-on brightness** *(optional)* | Brightness applied when the light turns on *automatically* (by occupancy, a door opening, a turn-on trigger, illuminance going dark, or a schedule window). Manual turn-ons keep their own brightness. Blank = automatic turn-ons use the real lights' own last/default brightness. Range 1 to 100 % |
| **Auto-on color mode** *(optional)* | Whether automatic turn-ons apply the color temperature below, the color below, or (**None**) neither. Only the selected field is used, and choosing **None** is how a previously set color is cleared, since the color fields themselves can't be blanked once set. Left blank (as it starts while no color is set), both fields are kept as entered, so the form rejects setting both |
| **Auto-on color temperature** *(optional)* | White color temperature applied on automatic turn-ons, for members that support it (a warm hallway at night). Manual turn-ons keep their own color. Range 2000 to 6500 K |
| **Auto-on color** *(optional)* | RGB color applied on automatic turn-ons, for members that can show it. Manual turn-ons keep their own color |
| **Turn-on selection entities** *(optional)* | The `select` entity to set immediately before MoLight turns the lights on, for example the preset select exposed by WLED. With more than one, such as a WLED strip's preset and playlist selects, the option goes to the first that offers it. Choosing one opens a second step where the fixed/fallback option is picked from their currently offered options |
| **Option source entity** *(optional)* | An `input_select` or a different `select` whose current state supplies the option at each turn-on. The turn-on selection entities themselves are excluded. This lets Home Assistant automations, calendars, seasons, or any other logic decide the selection without duplicating that logic in MoLight |
| **Fixed/fallback option** *(required when a turn-on selection entity is chosen)* | The option to apply when no option source entity is configured, or when it is missing, unavailable, unknown, or does not match an option offered by a turn-on selection entity. It can represent a preset, theme, mood, mode, or any integration-specific choice |
| **Auto-on transition** *(optional)* | Seconds. Fade time for automatic turn-ons. Blank or `0` sends no transition. Manual turn-ons don't use it; a `transition` passed on the service call is forwarded instead. Range 0 to 300, in 0.1 s steps |
| **Auto-off transition** *(optional)* | Seconds. Fade time for automatic turn-offs (the timer finishing, bright forcing off, a schedule window ending). A manual off doesn't use it: it is immediate unless the service call passes a `transition` of its own, which is forwarded. A turn-off trigger's off does use it. Range 0 to 300, in 0.1 s steps |

***Off warning sequence*** (collapsed):

| Field | Description |
|---|---|
| **Effect duration** | Seconds. Default `0` (disabled), range 0 to 3600. When the turn-off timer finishes, first show the effect stage for this long instead of turning off (see [Off warning sequence](#off-warning-sequence)) |
| **Effect brightness** | Brightness during the effect stage. Default `0`, range 0 to 100 %. `0` blinks the real lights fully off for a distinct "about to turn off" flash |
| **Effect color mode** *(optional)* | Like the **Auto-on color mode** field: picks the effect color temperature, the effect color, or **None** (which also clears a previously set effect color) |
| **Effect color temperature** *(optional)* | White color temperature during the effect stage, for members that support it, so color-temperature-only bulbs can show a color too. Requires an effect brightness above `0`. Range 2000 to 6500 K |
| **Effect color** *(optional)* | RGB color during the effect stage, for members that can show it. Requires an effect brightness above `0` (a blink fully off has no color to show) |
| **Effect transition** *(optional)* | Seconds. Fade time into the effect brightness. Must fit within the effect duration (a transition on a disabled stage is rejected too). Range 0 to 300, in 0.1 s steps |
| **Warn duration** | Seconds. Default `0` (disabled), range 0 to 3600. After the effect stage, the light stays on this long before finally turning off, giving you time to re-trigger |
| **Warn brightness** *(optional)* | Brightness during the warn stage. Blank keeps whatever brightness the light had before the warning began (full brightness if it never reported one). Range 1 to 100 % |
| **Warn color mode** *(optional)* | Like the **Auto-on color mode** field: picks the warn color temperature, the warn color, or **None** (which also clears a previously set warn color) |
| **Warn color temperature** *(optional)* | White color temperature during the warn stage, for members that support it. Blank keeps the color the lights already had. Range 2000 to 6500 K |
| **Warn color** *(optional)* | RGB color during the warn stage, e.g. red to make the warning hard to miss. Blank keeps the color the lights already had |
| **Warn transition** *(optional)* | Seconds. Fade time into the warn brightness. Must fit within the warn duration. Range 0 to 300, in 0.1 s steps |

### Attributes

| Attribute | Description |
|---|---|
| `molight_state` | Current state-machine state, as a lowercase value: `idle`, `active`, `occupied`, `countdown`, `scheduled`, `standby`, `effect`, `warn` |
| `auto_off_held` | Whether auto-off is currently held (Auto-off switch off or a keep-on entity on) |
| `finishes_at` | Timestamp of when the running turn-off timer and any off warning stages after it finish: the light then turns off, or drops to [standby](#standby). Null while no timer runs: off, occupied, in a follow-mode window, at standby, auto-off held or a blank turn-off timeout. It does not predict anything that can end the on-period sooner, such as a schedule end, going bright or a turn-off trigger. Not restored: a restart starts a fresh timer, which finishes no earlier than an [extended](#extending-the-timer) end |
| `extended_until` | Timestamp of the extended end that [`molight.extend_timer`](#extending-the-timer) set for this on-period: no timer finishes before it. Null when none is in force, and once it has passed. While a timer runs, `finishes_at` is that end or a later one, plus the off warning stages; while none runs, as in an occupied room, this is the only sign of it. A room that stays occupied past the end writes no new state, so a consumer should take a time in the past as none |
| `turned_on_by` | Why the current on-period started: the `reason` of the `turned_on` [event](#events) that began it. It does not change during the on-period: a dim, a second visit or a turn-on of a light that is on leaves it, and raising a light from standby starts a new one. Null while the light is off or at [standby](#standby), and while it is on with no `turned_on` sent: a real light lit by MoLight's own select call or left on after a failed command, or a light at standby that a schedule boundary left on. A restart keeps it while the on-period goes on |
| `turned_off_by` | Why the light last turned off: the `reason` of its last `turned_off` [event](#events), leaving out those with `standby` set. Null while the light is on or at [standby](#standby), until its first `turned_off`, and again until the next one if it was on at a restart. A turn-on that ends while it waits for its [selection](#turn-on-selection), cancelled or turned off, sends no `turned_off`, so the light then shows the earlier reason again. A restart that finds the light still off keeps it |
| `schedule_state` | Whether the light's schedule is `on` or `off` now: a copy of the schedule's own state, for a dashboard. With a gate-mode schedule, occupancy, a door or a turn-on trigger can turn the light on only while it is `on`. It says nothing about the other things that can keep the light off, such as a bright room. Null when the light has no schedule and while the schedule is missing, `unavailable` or `unknown`. Not recorded, and not restored: a restart reads the schedule again |
| `schedule_next_change` | When the light's schedule next turns `on` or `off`: a copy of the schedule's own `next_change`, for a dashboard. It does not say what the light does then: a follow-mode light normally turns on or off, a gate closes or opens, and a Virtual Scheduled Light switches settings. Null when the light has no schedule, while the schedule is `unavailable`, and when the schedule has no `next_change`: a mirror schedule has one only when its source is a Schedule helper. Not recorded, and not restored: a restart reads the schedule again |
| `last_on_physical` / `last_on_virtual` | Timestamp of the last physical turn-on vs. the last virtual turn-on |
| `last_on_occupancy` / `last_on_illuminance` | Timestamp of the last turn-on caused by occupancy vs. going dark |
| `last_on_door` | Timestamp of the last turn-on caused by the door opening |
| `last_on_turn_on_trigger` | Timestamp of the last turn-on caused by a [turn-on trigger](#triggers) |
| `last_off_manual` | Timestamp of the last manual off; a restart uses it to keep a manual off over presence that the light already had |
| `last_brightness_change_physical` / `last_brightness_change_virtual` | Timestamp of the last brightness change from each source |
| `last_color_change_physical` / `last_color_change_virtual` | Timestamp of the last color change from each source |
| `last_turn_on_selection_option` / `last_turn_on_selection_source` | The last successfully applied turn-on selection and where the value came from: the option source entity's entity ID, or `fixed`. Both start empty after a restart (see [Turn-on selection](#turn-on-selection)) |
| `warning_active` | Whether an off warning sequence is currently running; a restart mid-warning uses it to undo the interrupted warning and restore the pre-warning brightness and color |
| `pre_warn_brightness` / `pre_warn_color` | Brightness and color saved before an off warning sequence, so a restart mid-warning can restore them; null except mid-sequence |
| `schedule_window_start` | Follow-mode window marker used for restart catch-up |
| `schedule_window_schedule` | The follow schedule that marker was saved for; a marker saved for another schedule is not restored |
| `bright_forced_off` | Whether the light is off because going bright forced it off; only then can going dark resume the on-period |
| `bright_resume_until` | While `bright_forced_off`: when the timer that going bright interrupted would have finished, or one timeout after the off for a light that presence was holding. Going dark before then resumes the on-period; null when only a sensor's `latest_occupied_time` can |
| `active_settings` / `active_settings_schedule` | Virtual Scheduled Light only: which settings are active and the schedule it was derived from (see [Virtual Scheduled Light](#virtual-scheduled-light)) |
| `schedule_end_off_pending` | Virtual Scheduled Light, or a regular Virtual Light under **Gate and turn off**: whether a schedule end off is pending until an auto-off hold releases. It survives a restart, and any off, or a new window starting, drops it |
| `standby_suppressed` | Virtual Scheduled Light only: whether a manual off has turned [standby](#standby) off until the next schedule boundary |
| `manual_off_cleared` | Virtual Scheduled Light only: whether a schedule boundary has ended the last manual off, so a restart does not bring it back |
| `active_settings_window_start` | Virtual Scheduled Light only: the schedule window the inside settings are running in, so a restart in a later window is treated as a boundary |
| `occupancy_sensor` / `maintain_occupancy_sensor` / `illuminance_sensor` / `schedule_sensor` / `door_sensor` | The light's sensor of each kind, null when it has none |
| `illuminance_mode` / `schedule_mode` / `door_mode` | The mode of that sensor, null when the light has no such sensor. `schedule_mode` is always null on a Virtual Scheduled Light, whose schedule picks the settings |
| `occupancy_turn_on` | What turns the light on for occupancy: `molight`, `own_system` or `own_system_then_molight` (see [Occupancy turn-on by the light's own system](#occupancy-turn-on-by-the-lights-own-system)). Null when the light has no occupancy sensor |
| `keep_on_entities` | The light's keep-on entities, an empty list when it has none |
| `turn_on_trigger_count` | How many [turn-on triggers](#triggers) the light has. A trigger with `enabled: false` is not counted. One whose `enabled` is a template is counted whatever it renders: Home Assistant renders it once, as it attaches the trigger |
| `standby_brightness` | The [standby](#standby) brightness in percent, null without standby |
| `settings_preset` | The name of the [settings preset](#virtual-light-preset) the light uses, null while it uses its own settings |

The attributes from `occupancy_sensor` down show how the light is set up, for a dashboard. They are read from the settings the light uses, its own or a [settings preset](#virtual-light-preset)'s, and are not recorded. On a Virtual Scheduled Light they show the active settings, so they can change at a schedule boundary.

### State machine

```
IDLE       lights off, no timer
ACTIVE     lights on, no occupancy; the turn-off timer running, if the light has one
OCCUPIED   lights on, occupied, timer suspended
COUNTDOWN  occupancy cleared, turn-off timer running
SCHEDULED  lights on inside a follow-mode window, no timer
STANDBY    lights at a Virtual Scheduled Light's standby brightness, no timer
EFFECT     automatic turn-off imminent, showing the effect stage
WARN       automatic turn-off imminent, showing the warn stage
```

- `IDLE` + manual turn-on → `ACTIVE` (timer starts)
- `IDLE`/`ACTIVE`/`COUNTDOWN` + the occupancy sensor becomes occupied → `OCCUPIED`, when it's dark and, with a gate-mode schedule, inside its window (in illuminance **Gate only** mode only an `IDLE` light needs the dark)
- light on + already occupied → `OCCUPIED` (adoption), so a timer never finishes despite presence: a manual turn-on while the occupancy sensor is on, or illuminance going dark or a gate-mode schedule window starting while the light is on
- `OCCUPIED` + occupancy clears → `COUNTDOWN`, anchored to the sensor's `latest_occupied_time`
- `ACTIVE`/`COUNTDOWN` + timer finishes → `EFFECT` → `WARN` → `IDLE` (with both stages disabled this collapses to going straight to `IDLE`)
- any state + all real lights turned off physically → `IDLE`
- follow-mode window start → `SCHEDULED`; occupancy and illuminance are ignored until the window ends
- with no turn-off timeout, occupancy clearing goes back to `ACTIVE` and no timer is armed (see [No turn-off timeout](#no-turn-off-timeout))

Manual control is never gated: the user can always turn the virtual light on, even when it's bright or outside a schedule window.

Details:

- **Adopting a light that is on** is not blocked by the schedule modes **Gate and switch state** and **Gate and keep state**, which only gate turning an off light on, nor by bright in illuminance **Gate only** mode: the lux sensor may be reading the light itself.
- **When the timer finishes:** the lights go off at `latest_occupied_time + turn-off timeout`, so each sensor's occupancy timeout is respected. The wall-clock wait after the sensor clears is therefore `turn-off timeout - occupancy timeout`, which is why the former must be the larger of the two (the flows enforce it).
- **Turn-off timer after a false detection:** a false detection leaves `latest_occupied_time` at an earlier visit, so a manual, door or turn-on trigger turn-on since then keeps its full turn-off timeout instead. So does one physically dimmed or recolored, also while occupancy had it on, and a fresh timer started since (a hold released, the door closed) is not cut short either.
- **Follow-mode boundaries** are edge-triggered, so manual changes mid-window stand, including turning the light back on, which rejoins the window instead of starting a timer. An all-day (00:00 → 00:00) schedule starts a new window every midnight without turning `off` in between, so a light turned off manually comes back on at midnight.

**Precedence when sources conflict.** With several sources configured on one light, control resolves top-down:

1. **Manual control**: always wins and is never gated; a manual off turns the light off from any state. A manual off in the middle of a follow-mode schedule window drops to `IDLE` and hands control back to the sensors until the next window boundary. A [turn-off trigger](#triggers)'s off is a manual off made by MoLight, and wins the same way.
2. **[Holding auto-off](#holding-auto-off)**: while the Auto-off switch is off or a keep-on entity is on, every *automatic* turn-off below (timers, forced offs, schedule window ends) is suspended; only a manual off still turns the light off.
3. **Follow-mode schedule window**: while `SCHEDULED`, the window owns the light, and occupancy, maintain, illuminance, and door changes are ignored entirely (window start forces on, window end forces off).
4. **Forced offs**: bright in illuminance **Control** mode and a **Gate and turn off** schedule window ending both turn the light off even while the occupancy sensor is occupied or a door is held open.
5. **Occupancy and door opening**: turn the light on only when it's dark (illuminance off) *and* inside a gate-mode schedule window; otherwise lowest priority. In illuminance **Gate only** mode, bright only stops them turning an off light on (or raising [standby](#standby)), so they hold and re-trigger a light that is on. An **Open & close** door then holds the light like occupancy until it closes. A [turn-on trigger](#triggers) is gated like a door opening, and holds nothing.

**Going dark can turn the lights on again.** Illuminance is mostly a gate, but its `on → off` (bright → dark) edge also acts while the lights are off:

- If the occupancy sensor is occupied (or an **Open & close** door is open), the lights come on and are held.
- Otherwise, if going bright forced the lights off and that on-period still has time left, the lights come back on for just that remainder.

This covers the "lights forced off by a bright morning, then a dark storm rolls in" case without turning the lights on again in long-empty rooms. Such turn-ons are recorded in `last_on_illuminance`.

How long a forced-off light's on-period can still be resumed:

- **Until the later of two moments:** when the timer that going bright interrupted would have finished, and one turn-off timeout after the room was last occupied (the `latest_occupied_time` of the occupancy or maintain occupancy sensor).
- **The interrupted timer** is the one running at that moment, however it was started or restarted: a turn-on, a physical dim or recolor, a released keep-on entity or Auto-off switch, a sensor clearing, a door, or a schedule boundary. Its end is saved as `bright_resume_until`, so a restart keeps it.
- **A light that presence was holding** had no timer running: someone was there when going bright turned it off, so it counts as lasting one timeout from that moment, or longer if the sensors then report a later departure or its timer was [extended](#extending-the-timer) past that.
- **A light in its off warning sequence** had no timer left either, and only a recent `latest_occupied_time` brings it back.
- **Other endings are final:** an on-period that ended any other way (a manual off, the timer, a schedule window ending) is never resumed, and one that going bright cut short is over as soon as such an end comes while the light is off: a manual off, a **Gate and turn off** window ending, or a Virtual Scheduled Light's *Turn off* schedule end, the last also when crossed while Home Assistant was down. *Keep state* and *Switch state* carry an on-period past the end, so they still resume it.

### Off warning sequence

By default the light turns off the instant its timer finishes. Setting the **Effect duration** or **Warn duration** flags the impending turn-off first, so a room isn't dropped into darkness without notice:

1. **Effect stage**: *effect duration* seconds during which the real lights that are on are driven to the *effect brightness* (`0` blinks them fully off). Skipped when its duration is `0`.
2. **Warn stage**: *warn duration* seconds at the *warn brightness* (or, if blank, the brightness each real light already had), then the lights turn off. Skipped when its duration is `0`.

Each stage can also show an optional **color**: a white color temperature *or* a color, so color-temperature-only bulbs can show one too, and a red warn stage is much harder to miss than a dim. Color-capable members show it; brightness-only members just show the stage brightness. A warn stage without a color of its own undoes an effect-stage recolor. One caveat: most lights restore their last color on the next turn-on, so after an automatic turn-off that ended at the warn color, the *real* lights' next manual turn-on may come back in that color (the same already applies to the warn brightness).

Each stage can fade into its brightness over its optional *transition* time; a transition must fit inside its stage (a transition, brightness, or color on a disabled stage is rejected rather than silently ignored).

Throughout both stages the virtual light stays on. **Any re-trigger during the sequence behaves exactly as if the turn-off timer were still running**: the occupancy or maintain occupancy sensor becoming occupied, a manual turn-on, or a physical dim cancels the warning.

- **What the lights go back to:** a re-trigger that carries no brightness or color of its own (occupancy, a turn-on without an explicit brightness) restores the pre-warning brightness and color, so the interruption leaves no trace. A physical turn-on, dim or recolor brings its own values, which are honored instead. With several real lights, the one physically changed keeps those values and the others go back to their pre-warning brightness and color. The restore is deliberately immediate (no configured transition).
- **Relative steps:** a `brightness_step` or `brightness_step_pct`, as a voice assistant's "brighter" sends, starts from the effect or warn brightness the light reports, so it can land dimmer than before the warning or turn the light off. A Virtual Remote's brightness buttons step from the pre-warning brightness instead.
- **Holds and forced offs:** holding auto-off mid-sequence cancels it the same way, and the forced-off rules (bright in illuminance **Control** mode, a **Gate and turn off** or follow schedule window ending) still turn the lights off during the sequence, just as they would while the timer runs.

### Maintain occupancy sensor

The maintain occupancy sensor holds an already-on light on while it is occupied, but never turns the light on. Unlike a combined sensor's *maintain sensors* (which only extend occupancy started by a trigger sensor), it holds the light regardless of how it was turned on: a manual turn-on or occupancy. Typical use: an over-sensitive presence sensor (mmWave) that would false-trigger as an occupancy source but is perfect for keeping a room lit while someone sits still.

- The light being on with the maintain occupancy sensor on means `OCCUPIED`, whether the sensor turns on later, was already on at turn-on time, or both were already on at startup. Illuminance/schedule gating doesn't apply, since this is not a turn-on.
- The turn-off timer starts only when the occupancy sensor *and* the maintain occupancy sensor are both clear, anchored to the latest `latest_occupied_time` of the two.
- Forced offs still win, exactly as they do over the occupancy sensor: bright in illuminance **Control** mode, a **Gate and turn off** schedule window ending, and a manual off all turn the light off immediately; a follow-mode window owns the light entirely.
- The false-detection off delay applies to a maintain clear only when *both* sensors flagged their clears false; a genuine detection on either side earns the turn-off timer.

### Schedule modes

A schedule window has a **start**, when the schedule sensor goes `off → on` (22:00 for a 22:00 to 06:00 window), and an **end**, when it goes `on → off` (06:00). The **schedule mode** decides what each does and whether the window gates the sensors:

- **Follow** (`follow`): the window owns the light. The start turns it on, the end turns it off, and while it is on inside the window (`SCHEDULED`) occupancy, maintain, illuminance, and door changes are ignored. Outside the window nothing is gated: the sensors are fully live, so a motion sensor attached to a dusk-to-dawn porch light still lights it at 2pm.
  - *A real light coming back from `unavailable`* (a reboot, a power cut, an integration reload) is judged by what it was before, and only that real light is commanded. Inside the window, one that was on, or that comes back on, is sent the light's brightness and color again; if the whole light was off, it is sent the window's settings and the light turns on with it. Outside the window, one that was off and comes back on is turned off: whatever it booted into is not a manual turn-on. One that was off and comes back off stays off, and one that was on outside the window stays on, so a manual on or off stands (across a restart, only without a **Match the schedule after a restart** choice).
  - *A member that is still loading when Home Assistant starts* is not a member coming back from `unavailable`: its first state is handled by the [startup rules](#restarts-and-unavailability).
  - *Match the schedule after a restart* decides what a restart, an options reload or a switch to or from a [settings preset](#what-a-switch-does) does with a light that does not match its schedule window. **No** leaves it as found: a light found off inside the window is read as a manual off, and one found on outside the window is adopted with a fresh timer. **Inside its window** turns on a light found off inside the window, also over a manual off made before the restart. **Outside its window** turns off a light found on outside the window, also one turned on manually or by occupancy before the restart; an auto-off hold keeps it on. **Inside and outside its window** does both. A turn-on or turn-off made while Home Assistant is starting always stands, and a real light coming back from `unavailable` while Home Assistant runs is handled the same whatever the choice.
- **The three Gate modes** behave identically outside the window and at the start, and differ only at the end:
  - *Outside the window*, occupancy and the door cannot turn the light on. Manual control still works.
  - *At the start*, the gate lifts and presence that is already standing is re-checked: if the light is off and it is dark, the occupancy sensor already being occupied (or an **Open & close** door already open) turns it on; if the light is already on, that presence is adopted as `OCCUPIED`. Nothing is turned off at the start. This is why a hallway light can come on at 22:00 with nobody walking in: its motion sensor was already on.
  - *At the end*, for a light that is still on: **Gate and turn off** (`gate_turn_off`) forces it off. **Gate and switch state** (`gate_switch`) recalculates its state and timer from current illuminance and presence plus the occupancy and maintain occupancy sensors' `latest_occupied_time`, which can leave it on, start a timer, or find it already due (a light whose timer was [extended](#extending-the-timer) stays on at least until its extended end). **Gate and keep state** (`gate_keep`) leaves its state, hold, warning and timer untouched.

Take a hallway light gated 22:00 to 06:00 with a 5-minute timeout, and someone walking in at 05:58: under **Gate and turn off** the light goes out at 06:00; under **Gate and keep state** its timer finishes normally at 06:03; under **Gate and switch state** the finish time is recalculated at 06:00 from when occupancy last saw them.

The modes also differ for a light that is on outside the window. **Gate and switch state** and **Gate and keep state** only gate turning an off light on, so occupancy and an **Open & close** door can still hold or re-trigger it. Under **Gate and turn off**, a light that is on outside the window (turned on manually, or kept on past the window end while auto-off was held) ignores them.

The three Gate modes are the same three choices as a Virtual Scheduled Light's **At schedule end** action (**Turn off**, **Switch state** and **Keep state**); see [Virtual Scheduled Light](#virtual-scheduled-light).

### Door sensor

A door sensor drives a light, such as a pantry, closet, wardrobe or garage light, straight from a real door/contact `binary_sensor` (`on` = open). A garage door opener, door or gate that Home Assistant has as a `cover` works too: it counts as open in every state but `closed`, so `opening` lights the room and `closing` still holds it. Opening the door turns the light on, gated by illuminance and a gate-mode schedule exactly like occupancy: it only lights the room when it's dark (if an illuminance sensor is set) and inside a gate-mode window. What happens next depends on the **door mode**:

- **On open** (`open`): opening turns the lights on with the turn-off timer (`ACTIVE`), then the door is ignored. Closing does nothing and the timer finishes even if the door stays open. Re-opening re-triggers the timer. Use it when opening the door only means "someone came through here". Because only the opening counts, a door already standing open when a gate lifts (the room going dark or a gate-mode schedule window starting) does nothing in this mode; close and re-open it (contrast **Open & close** below). So does a door first seen already open, at startup or when its sensor comes back.
- **Open & close** (`open_close`): the open door *holds* the lights on with no timer (`OCCUPIED`, just like occupancy) for as long as it stays open, and closing starts the turn-off timer.
  - *The close defers to presence:* if the maintain occupancy sensor is still active, or an occupancy sensor that a bright reading in illuminance **Control** mode or being outside a **Gate and turn off** schedule window does not hold back, the lights stay `OCCUPIED`, because a closed door never cuts the lights over someone who the room still sees. An [auto-off hold](#holding-auto-off) also keeps them on: the countdown state is entered but, as with every hold, no timer runs until the hold releases.
  - *A door that is already open:* at startup an already-on light with the door open is adopted as `OCCUPIED`, and an off one is turned on, gated like a door opening. A standing-open door is re-checked when a gate lifts: the room going dark or a gate-mode window starting lights the room and holds it while the door stays open.
  - *Outside a **Gate and turn off** window*, a light that is on ignores the door, whether it was open already or opens later, so the door neither holds it nor restarts its timer by closing.
  - *Forced offs* (bright in illuminance **Control** mode, a **Gate and turn off** window ending, a manual off) still win over a held-open door, just as they do over occupancy.
  - *An unavailable door sensor:* the door sensor keeps its last known value, so a sensor that is briefly `unavailable` keeps holding. One that stays `unavailable` for 60 seconds, like a dead battery sensor, counts as closed, as it would at startup: the turn-off timer starts, and an open door that it reports later lights the room like one first seen at startup, unless the light was turned off manually since. A door sensor that is deleted or disabled is not treated as briefly `unavailable`: it counts as closed, and one that comes back is read as when first seen.

The door sensor is a plain real sensor, so its picker is narrowed to door-ish device classes (door, garage door, opening and window binary sensors; door, garage and gate covers) rather than to MoLight virtual sensors.

### Occupancy turn-on by the light's own system

Some lights can be turned on by their own system from an occupancy sensor, such as a Lutron Caséta dimmer in an occupancy group programmed in the Lutron app. That is about 0.85 s faster than the path through Home Assistant and MoLight. The **What turns the light on for occupancy** field lets the light's own system keep the turn-on while MoLight runs the turn-off, the timers and everything else.

- *Matching:* the occupancy sensor turning on opens a 1 second wait. A real light turned on from off inside it counts as an occupancy turn-on, exactly as if MoLight had sent it: the light is `OCCUPIED`, the false-detection off delay applies, the `turned_on` event says `occupancy`, and `last_on_occupancy` is set. A turn-on after the wait, or before the occupancy sensor turns on, stays `physical`.
- *Auto-on brightness, color and turn-on selection:* left blank, MoLight sends nothing. Set, MoLight sends them at the end of the wait, once every real light of the turn-on has reported, so a dimmer reaches its own system's brightness first and steps to MoLight's about two seconds later.
- *When its own system does not turn the light on* (a condition of its own, such as Lutron's **Active hours** set to **Only At Night**, or a lost radio command): with **Its own system**, MoLight leaves the light off and fires no event. MoLight then never turns the light on for occupancy, also not when it re-checks presence at a restart, when the room goes dark or when a gate-mode schedule window starts. With **Its own system, then MoLight**, MoLight turns the light on at the end of the wait, through its gates, so a MoLight illuminance sensor or schedule window can stand in for its own system's condition; re-checked presence turns the light on as usual.
- *Gates:* a turn-on by the light's own system skips MoLight's gates (illuminance, a gate-mode schedule window), since it already happened; MoLight does not turn the light back off, which would flash. Its own system's conditions still apply on its side. The door, virtual turn-ons, Virtual Remotes and the **Its own system, then MoLight** turn-on keep every gate.
- *Virtual Scheduled Light:* the choice is part of each settings set. Inside a follow-mode window the window owns the light, so the choice does nothing there. Lutron ties one occupancy group to one light, so set the occupancy sensor of every settings set that uses the choice to the sensor programmed in the Lutron app. A light at standby is raised by MoLight on the occupancy change, as with **MoLight**.
- *Restarts:* the wait is not saved, so a turn-on after a restart or reload in the middle of it is `physical`.

To set it up with Caséta: in the Lutron app, tap the sensor in the Device area, choose **Edit Device**, then **Lights & Fans to Include**, and include the dimmer (it must be in the sensor's room). Set the brightness that it turns on to under **Auto-On**, and check **Unaffected** under **Auto-Off**, so MoLight's timeout does the turn-off. **Active hours** limits when Auto-On applies (**All Day**, **Only At Night** or a custom time). In MoLight, wrap the same Caséta sensor in a Virtual Occupancy Sensor, use it as the virtual light's occupancy sensor and pick **Its own system**.

### Holding auto-off

Each virtual light also creates a companion **`<name> Auto-off` switch**. Auto-off is *held* while that switch is off **or** any configured keep-on entity is on:

- **Every automatic turn-off is suspended:** the timer, the false-detection off delay, bright-forces-off, and schedule window ends. The state machine keeps changing state; it just never arms a timer.
- **Turn-ons are unaffected** (occupancy, going dark, and schedule window starts still light the room), and a manual off always works.
- **When the last hold releases**, the light re-checks its rules:
  - A follow or **Gate and turn off** schedule window that ended while held turns it off now, as does being bright in illuminance **Control** mode.
  - Being occupied keeps it on, when it's dark / in-window like any adoption; once the light is on, neither bright in illuminance **Gate only** mode nor being outside a **Gate and switch state** or **Gate and keep state** schedule window stops it.
  - An active follow window keeps it `SCHEDULED`.
  - Otherwise a **fresh timer** starts, also for a light turned on manually outside a window, when no window ended while it was held.

Share one keep-on entity (e.g. `input_boolean.guest_mode`) across all your virtual lights for a global "don't touch the lights" toggle, or give a single room its own.

Details:

- **A keep-on entity that also has another role** holds before that role acts, so when a sensor that is both the light's illuminance sensor and a keep-on entity goes bright, it holds the light on instead of turning it off.
- **Unavailable keep-on entities:** one dropping to `unavailable`/`unknown` keeps its last known value (an unavailable keep-on entity never reads as releasing its hold, or as starting one). The one exception is startup, where there is no last known value to hold: a keep-on entity that is unavailable, unknown, or missing counts as not holding.
- **Restarts:** the Auto-off switch's state survives restarts, and a held light adopted at startup won't start a timer.
- **Deleted or disabled:** disabling or deleting the Auto-off switch entity releases its hold straight away, since such a switch can't be turned back on; re-enabling a disabled one brings back the state it had. A keep-on entity that is deleted or disabled stops holding in the same way.

### Extending the timer

The `molight.extend_timer` action adds time to the running turn-off timer, or keeps a light with no timer running on at least that long, for a dashboard button or a voice command that keeps the lights on a while longer:

```yaml
action: molight.extend_timer
target:
  entity_id: light.kitchen
data:
  duration:
    minutes: 30
```

The target is a Virtual Light or a Virtual Scheduled Light. `duration` is required, from 1 second to 24 hours.

- **While the timer runs**, it finishes that much later, and `finishes_at` shows the new end. A second call adds again. This includes the short timer after a false detection.
- **During the off warning**, the warning is cancelled, the pre-warning brightness and color are restored, and the timer runs for `duration` from now.
- **While the light is on with no timer running**, because the room is occupied or auto-off is [held](#holding-auto-off), it stays on at least `duration` from now: the timer that starts once the room clears or the hold is released finishes no earlier. `extended_until` shows that end, and a second call adds to it. The end is a floor, not an addition: a room that clears late enough gets its usual timeout.
- **Otherwise nothing happens:** the light is off, in a follow-mode window or at [standby](#standby), or it has a blank turn-off timeout and no timer running. The action never turns a light on.

The extended end stands for the rest of the on-period: no timer that starts later finishes before it.

- **The light stays on until the later of the two ends** when the room clears after more motion, when the light is turned on again, dimmed or recolored, when an auto-off hold is released, and when a *Switch state* or **Gate and switch state** schedule end recalculates the timer. A false detection does not cut it short.
- **Everything else that ends the on-period still turns the light off now**, and the extended end is forgotten: a manual off, a turn-off trigger, the end of a follow or **Gate and turn off** window, a *Turn off* schedule end, and going bright in illuminance **Control** mode. If the room gets dark again before the extended end, the light comes back for the time left, as after any bright spell, and timers started after that are normal ones.
- **The off warning still follows** when the timer finishes. A re-trigger during it starts a normal timer.
- **A restart or a settings change** keeps the extended end while the light is on (see [Restarts and unavailability](#restarts-and-unavailability)).

A script that keeps a light on for two hours, whether or not its sensor sees anyone:

```yaml
sequence:
  - action: light.turn_on
    target:
      entity_id: light.laundry
  - action: molight.extend_timer
    target:
      entity_id: light.laundry
    data:
      duration:
        hours: 2
```

Only the light that the action is called on changes. A virtual light inside it can still turn itself off at the end of its own timer (see [Wrapping another virtual light](#wrapping-another-virtual-light)).

### No turn-off timeout

Clear the **Turn-off timeout** field and the light runs no timer: for decorative lights that should stay on from before sunset until their schedule window ends, or a bedside lamp that only turns off manually.

- **No timer runs.** A manual turn-on, or one by occupancy, by the door or by going dark, leaves the light on, and releasing an auto-off hold or editing the light starts no timer either. Once occupancy clears the light shows `ACTIVE`, since there is no timer. A real light found on at startup is adopted the same way.
- **What still turns it off:** a manual off, a schedule window end (follow mode, **Gate and turn off**, or a Virtual Scheduled Light's **At schedule end** set to *Turn off*) and a false detection, which turns off the lights it lit after the full false-detection off delay. Bright in illuminance **Control** mode pauses the on-period rather than ending it: going dark brings the light back, hours later too, until one of these ends it.
- **Sensors are allowed.** An occupancy or door sensor can turn the light on, and the "at least the occupancy timeout" check is skipped in both directions: a blank timeout puts no ceiling on a sensor's occupancy timeout.
- **No effect or warn stage.** The stages only warn of a timer off, so the form rejects a blank timeout while either stage duration is above `0`.
- **A Virtual Scheduled Light** sets the timeout per settings set, so one can be blank and the other not. With a blank outside timeout, *Keep state* and *Switch state* leave the light on at the window end; a light raised from standby under a blank inside timeout stays raised until the window ends.

### Triggers

Anything Home Assistant can trigger on can turn a light on or off: a lock unlocking, a state held for ten minutes, a time, sunset, an event. **Turn-on triggers** and **Turn-off triggers** each take a list of triggers built in Home Assistant's own trigger editor, the one in an automation's When section, so every trigger and option that Home Assistant offers works, and MoLight defines none of its own. Each trigger in a list acts by itself. A trigger is an edge: it acts when it fires, and nothing is held or blocked afterwards.

- **A turn-on trigger** is an automatic turn-on, exactly like the door opening in **On open** mode. It only lights the room when it's dark (if an illuminance sensor is set) and inside a gate-mode schedule window; the lights come on with the auto-on brightness, color, selection and transition, and the turn-off timer runs (`ACTIVE`). The entity staying in its state does not hold the light.
  - *A light that is on* gets a fresh timer, and an off warning sequence is cancelled. One that occupancy, the maintain occupancy sensor or an **Open & close** door holds stays held.
  - *Inside a follow-mode window* (`SCHEDULED`) it is ignored: the window owns the light.
  - *A light at [standby](#standby)* is raised to the auto-on brightness, and the timer returns it to standby.
  - *Blocked by a gate*, it fires `turn_on_blocked` (see [Events](#events)).
- **A turn-off trigger** turns off a light that is on, and its off is a manual off made by MoLight, as if an automation had called `light.turn_off` on the virtual light. It turns the light off from any state and through an [auto-off hold](#holding-auto-off); the visit in progress does not turn the light back on; a light in a follow-mode window stays off until the next window boundary; standby stays off until the next schedule boundary. The lights fade over the auto-off transition. A light that is off is left as it is, and no event fires.

Details:

- **"On while":** a turn-on trigger with a matching turn-off trigger (unlocked, locked) keeps a light on between the two for as long as the turn-off timeout allows; leave the timeout blank for no timer, or use an **Open & close** door for a contact sensor.
- **Startup:** triggers are attached once Home Assistant has started, so nothing fires while it starts, and a change made while Home Assistant was down is not replayed.
- **A Virtual Scheduled Light** has its own triggers in each settings set, and only the active set's are attached. When both sets have the same triggers, they stay attached across a schedule boundary, so a `for` keeps counting.
- **The light itself** may be named in a trigger: a turn-off trigger on the virtual light being `on` for two hours turns it off whatever holds it.
- **Entities in a trigger** are Home Assistant's to resolve, as in an automation: a trigger is not rewritten when an entity gets a new entity ID, and stays when the entity is deleted. Edit it in Configure.
- **A trigger that Home Assistant rejects** is rejected by the form with Home Assistant's reason. One that can no longer be set up, such as a device trigger whose device is gone, raises a **Repairs** issue naming its position in the field, and the light's other triggers still work.

### Events

Each virtual light and each occupancy sensor creates a companion **`<name> Events` entity** (`event.<name>_events`; an [Entity ID](README.md#choosing-the-entity-id) typed when creating the light or sensor shapes it, so `light.kitchen` gives `event.kitchen_events` and `binary_sensor.hall_motion` gives `event.hall_motion_events`). It records what its light or sensor last did: its state is the time, `event_type` says what happened, and the attributes say why and what was set. Trigger on it with Home Assistant's **Event received** trigger, which lists the event types; an attribute such as `reason` is a condition on `trigger.to_state.attributes`. An event can fire before the light's own state has changed: at `turned_off` the light may still read `on`. In an automation triggered by an event, use the event's attributes, not the light's state.

| Event type | When | Attributes |
|---|---|---|
| `turned_on` | An on-period started, or a light at standby was raised | `reason`: `virtual` (through the virtual light), `physical` (a real light changed by something other than MoLight: a wall switch, another automation, the Home Assistant UI), `wrapped` (a wrapped virtual light lit itself: its own sensor, schedule or standby), `occupancy`, `door`, `turn_on_trigger` (a [turn-on trigger](#triggers) fired), `illuminance` (going dark with presence, or with the light off where it should be at standby), `resume` (going dark resumed an on-period that going bright cut short), `schedule_start` (a follow window, or a Virtual Scheduled Light switching to its inside settings), `startup` (a restart found the lights switched on while Home Assistant was down, the light off where it should be at standby, or a follow-mode light off inside its schedule window under **Match the schedule after a restart**). `standby`: whether the lights came on at the standby brightness. `brightness` (0 to 255), `color` (`color_temp_kelvin` or `hs_color`) and `selection` (the turn-on selection option): what MoLight commanded, null when it sent none; for `physical`, `wrapped` and lights a restart found on, what the real light reported with its on, which for a wrapped virtual light is often no brightness yet; for an `occupancy` turn-on by the light's own system (see [Occupancy turn-on by the light's own system](#occupancy-turn-on-by-the-lights-own-system)), what MoLight sends after it, or else what the real light reported |
| `turned_off` | An on-period ended | `reason`: `virtual`, `physical`, `wrapped` (a wrapped virtual light turned itself off: its timer, a stage blinking it off, its schedule), `timer`, `false_detection` (the false-detection off delay ended), `turn_off_trigger` (a [turn-off trigger](#triggers) fired), `bright`, `schedule_end` (a follow window, a **Gate and turn off** window or a Virtual Scheduled Light's turn-off boundary, including one applied after a restart or a hold), `startup` (a restart found the lights off, switched off while Home Assistant was down, or found a follow-mode light on outside its schedule window under **Match the schedule after a restart**), `rejected` (a real light's integration rejected the turn-on, so nothing lit after the `turned_on`), `gone` (the only lit real light was deleted or disabled, so it can never report again). `standby`: whether the lights stayed at standby instead of turning off |
| `off_warning` | The off warning sequence advanced | `stage`: `effect`, `warn` or `cancelled` (a re-trigger ended the sequence with the lights on, or a restart undid the stage it landed in). `off_in`: seconds until the lights go off from this moment, null at `cancelled`. `standby`: whether the sequence ends at standby. `brightness`, `color`: the stage's look; at `cancelled`, the look the lights show after it |
| `turn_on_blocked` | A trigger that would have lit the room was blocked by a gate: the room was too bright, or it was outside a gate-mode schedule window. Also fires when the room goes dark outside a gate-mode window with someone already in it. Never fires for a light at standby, which is already on | `trigger`: `occupancy`, `door` or `turn_on_trigger`. `reason`: `bright`, or `schedule` (outside a gate-mode window) |
| `adjusted` | A manual change to the brightness or color of a light that is on | `reason`: `virtual` or `physical`. `brightness`, `color`: what changed, null for the one that did not |

A Virtual Occupancy Sensor or Virtual Combined Occupancy Sensor has one event type, its own judgment of a visit (see the **False-detection grace** setting under [Virtual Occupancy Sensor](#virtual-occupancy-sensor)):

| Event type | When | Attributes |
|---|---|---|
| `false_detection` | A clear was flagged a false detection | `on_duration`: seconds the visit lasted; null on a combined sensor whose trigger sensors did not see the visit start |

Counting blips is a trigger on the sensor's Events entity. A light turned off because of one fires `turned_off` with reason `false_detection` on its own Events entity, so the two can be listened to separately.

These tables are a contract: the event types, attribute names, reasons and stages listed here will never be renamed or removed in a later release, only added to, so an automation written against them keeps working. A later release can add an event type, a reason, a stage or an attribute, so a condition should list the values it wants, not exclude the ones it doesn't. A re-send after a slow turn-on selection, a real light back from `unavailable` while the light is on and a restart that re-applies a look are not events: they continue an on-period. A wrapped virtual light's own look changes (see [Wrapping another virtual light](#wrapping-another-virtual-light)) fire nothing at the wrapping light; its own on and off are `turned_on` and `turned_off` there with reason `wrapped`.

A spoken warning before an automatic turn-off needs no change on the light itself: set the **Effect duration** to `0` and leave the **Warn brightness** and colors blank, so the warn stage changes nothing visible, then:

```yaml
triggers:
  - trigger: event.received
    target:
      entity_id: event.hallway_events
    options:
      event_type:
        - off_warning
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.stage == 'warn' }}"
actions:
  - action: tts.speak
    target:
      entity_id: tts.home_assistant_cloud
    data:
      media_player_entity_id: media_player.hallway
      message: "Hallway lights off in {{ trigger.to_state.attributes.off_in }} seconds."
```

### Wrapping another virtual light

A virtual light can control another virtual light. The wrapped light keeps its own timer, sensors, stages and schedule, and adding one in the form brings up a step that points this out before the light is saved.

- **What the wrapped light does by itself** (its timer turning it off, a warn stage dimming it, its own sensor lighting it) is not a physical change for the light that wraps it. A wrapping light with a 300 s timeout over a wrapped light with a 60 s one goes off after 60 s without recording a manual off. Turn off the wrapped light's Auto-off switch when the wrapping light's timeout should govern.
- **A manual change counts for both:** a physical change on the wrapped light's bulbs, or a command through its entity, also a turn-on of a wrapped light that is already on.
- **A wrapped light that reloads**, as it does when its settings are saved, comes back as its own [startup rules](#restarts-and-unavailability) leave it, and that is shown as what it did by itself: no manual off and no physical turn-on is recorded, and the other wrapped lights are not commanded. It is only sent a command it missed while it was unloaded: a turn-on if the wrapping light is still on, a turn-off if it is still off.
- **Light groups:** a light group that contains a virtual light is rejected, since through the group what that light does by itself would look like a manual change; add the group's lights directly instead. A light group changed afterwards to contain a virtual light is still controlled, and what that light does by itself is told apart from a manual change there too.

### Brightness, color, and transitions

The virtual light supports brightness when its real lights do. Like color and transitions, that is derived from the members, so a virtual light wrapping only smart plugs or non-dimmable bulbs offers on/off only, rather than a slider none of them can move. Physical brightness changes on the real lights count as human activity and restart a running timer; brightness `0` is treated as off (and `0 → non-zero` as a turn-on). Physical and virtual changes are tracked separately (`last_brightness_change_physical` / `_virtual`), as are the reasons the light last turned on (`last_on_physical` / `_virtual` / `_occupancy` / `_illuminance` / `_door`).

Color works the same way, and its capabilities come from the real lights:

- The virtual light offers a color wheel when any member can show a color and a color-temperature slider when any member supports one, and falls back to brightness, or to plain on/off when no member dims at all.
- Mixed setups need no configuration: a color command goes to *all* members in one call and Home Assistant filters/converts it per light, so the bulbs that can go red go red and the rest just dim.
- The virtual light mirrors the first lit member's color, and a physical recolor restarts a running timer exactly like a physical dim (`last_color_change_physical` / `_virtual`).
- The virtual light offers no flash, effects or white mode: a `flash`, `effect` or `white` passed to `light.turn_on` is dropped, and the lights simply turn on as a virtual turn-on.

**Auto-on brightness and color.** An optional **auto-on brightness** sets the brightness whenever the light comes on *automatically*; manual turn-ons are left alone, so you can dim the room manually without it snapping back. An **auto-on color temperature** *or* **auto-on color** does the same for color, such as warm white for the night-time hallway. A color temperature outside the range the real lights span is still sent as configured; they come on at the nearest one they have, and that is the one the virtual light reports.

**Transitions.** A transition is a fade: the seconds a light takes to reach its new brightness or color. Like auto-on brightness and color, the **auto-on** and **auto-off transitions** apply only to automatic actions; flipping the switch always responds immediately. A blank transition sends no `transition` attribute at all, so lights keep their integration's default behavior.

Those configured transitions are separate from a `transition` you pass on the service call yourself. A virtual light forwards that to its real lights, so `light.turn_on`/`light.turn_off` with a transition, or a scene applied with one, works as it would against the real lights. Home Assistant drops the transition per member for any bulb that can't do one. The virtual light offers transitions whenever any member can fade, and keeps offering them while a member hasn't reported in yet, so a bulb that is slow to appear at startup can't silently cost you a transition.

### Turn-on selection

An optional **turn-on selection entity** lets MoLight choose a preset, theme, mood, mode, or other integration-specific setting through a `select` entity before turning on. For example, WLED exposes its presets this way. MoLight selects the resolved option first, waits for that service call to finish, and then turns on the member lights. This happens for both virtual and automatic turn-ons. A physical member-light turn-on is left alone because applying a selection afterward could overwrite that physical change.

**Several select entities.** The **Turn-on selection entities** field takes more than one `select` entity, for a device that splits its choices over several. WLED offers its presets and its playlists as two selects, so list both to choose either kind by name. At each turn-on the option goes to the first listed entity that offers it, and to that one only: a name that two listed entities offer goes to the one listed first. A listed entity that is missing or unavailable is skipped, as a WLED playlist select is while the strip has no playlists.

**Fixed/fallback option.** After choosing the turn-on selection entities, the next step shows a **fixed/fallback option** picker populated from them, each option once, instead of requiring an exact value to be typed.

- If the options of a turn-on selection entity cannot be read during setup, as when the entity is missing, any entered value is accepted (like every capability check in the forms, this only rejects a provable mismatch), and the value is instead verified at each turn-on.
- An option is stored exactly as a turn-on selection entity offers it, including any leading or trailing spaces. Spaces typed around an option are ignored when that leaves a single option, both in the form and at each turn-on.

**Option source entity.** For conditional behavior, choose an **option source entity**: an `input_select` or another `select` whose current state is copied to the first turn-on selection entity that offers it at turn-on time. Home Assistant can then change that helper from a calendar or automation. For example, it can select a holiday theme during a date range, a game-night theme when the local team is playing, and the normal theme otherwise.

- When the entities offer their option lists during setup, MoLight requires the option source entity to have at least one option in common with a turn-on selection entity; it may still offer a subset or superset of their options.
- If the option source entity is unusable or its current value is not offered by any turn-on selection entity, MoLight uses the required fixed/fallback option.
- The option source entity is read only when MoLight turns the light on; changing it while the light is already on does not reapply the selection.

**Settings Preset select entities.** The **Turn-on selection entities** field does not list the Settings Preset select entity of any light. Setting one switches that light's settings, and a light that set its own as it turned on would reload and stay off. One can be the option source entity, which is only read. What is chosen in it also counts while its light reloads. If a WLED strip has a preset of its own that is also called "Decorative", picking the settings preset "Decorative" on a light makes the strip use its "Decorative" at the light's next turn-on.

**When no selection can be applied.** A turn-on selection entity's option list can change after configuration. If at turn-on time neither the option source entity's value nor the fixed/fallback option is offered anymore, every turn-on selection entity is missing or unavailable, the call fails, or the call has not finished after 10 seconds, MoLight logs a warning and turns the lights on without applying any selection (the same problem warns once, then only in the debug log until a selection applies again): a renamed preset or a select that never answers must never leave the room dark. A call given up on is canceled. A turn-on selection entity that is available but has no option chosen (`unknown`, as a WLED preset select reports after a change in the WLED app) still gets the option.

**Attributes.** The last successfully applied value and where it came from are exposed as `last_turn_on_selection_option` and `last_turn_on_selection_source`. `last_turn_on_selection_source` holds the option source entity's entity ID, or `fixed` when the fixed/fallback option was applied. Both keep the last *successful* selection when a later one cannot be applied. Neither attribute is restored, so both are empty after a restart or an options edit until the next selection is applied.

**While the select call is in progress.** The virtual light itself reports `on`, at the brightness and color asked for, as soon as it accepts the turn-on, so a toggle or a brightness step made while the select call runs acts on a light that is on: two quick brightness-up clicks on a remote add up, and a second toggle turns the light off again. If something cancels the turn-on before it is sent, the virtual light reports `off` again and the member lights are never lit. During the wait:

- **A physical change wins.** A real light physically turned on, dimmed or recolored while a turn-on, automatic or made through the virtual light, is still waiting for the select call keeps what was physically set: the later action wins, the waiting turn-on is dropped, and the on-period is the user's.
- **A real light that only reports in already lit** (it was still loading) was not physically changed, and the turn-on is still sent.
- **A real light that the select call itself turns on** (a preset or a scene script that lights it) is not taken for a physical change. That holds when the change is reported under the select call, and, while the call is in progress, for any real light on the same device as a turn-on selection entity (a WLED preset that includes "on" reports the light by a push of its own), also when a Virtual Scheduled Light switches to its other settings before the call has finished. A change made at that device itself during those moments cannot be told apart, and the waiting turn-on is sent over it; a command to that light from a user or an automation in Home Assistant can, and it stands as a physical change.
- **A newer command that replaces the waiting turn-on**, such as a brightness change on a light that is already on, a drop to standby or an effect or warn stage, is sent at once, and sent again when the call finishes: the preset may land on top of it, and the real lights end at the command sent last, not at the preset's own brightness.
- **A real light that loads, or comes back from `unavailable`, as off** is not taken for a turn-off: the turn-on is still sent, and no manual off is recorded.
- **A re-send to a real light back from `unavailable`** applies the selection only when a turn-on selection entity is on that real light's device, or on no device. Real lights that come back together get one select call and one command.
- **Schedule ends and holds:** the turn-on already counts as an on light. A schedule end or a gate-mode window end that would turn an on light off cancels it, virtual or automatic, instead of letting it light the room afterwards, and releasing an auto-off hold then applies whatever the hold was keeping from it, an end's off or the turn-off timer.
- **The turn-off timer:** when it finishes while a turn-on made through a virtual light that is already on is waiting, the turn-off or the drop to standby waits too. The turn-on then cancels it and the on-period goes on. If the turn-on is canceled instead, the light turns off or drops to standby within about a second.

### Restarts and unavailability

**Startup and reloads**

- Until Home Assistant has finished starting, a virtual light reports the state it had when Home Assistant stopped (on or off, `molight_state` and, on a Virtual Scheduled Light, `active_settings`), then works out its real state. A light that was on does not flick to `off` and back at startup, a virtual light that wraps another one reads its saved state, and a crash or power cut shortly after a restart restores the state the light really had. A service call made before startup finishes is acted on at once and stands.
- Real lights already on at startup are adopted (`ACTIVE` with a fresh timer); an occupied occupancy sensor (when dark and, with a gate-mode schedule, inside its window) is adopted as `OCCUPIED`.
- A restart landing mid-warning restores the pre-warning brightness and color on real lights that are still lit. Real lights found off, as during an effect stage that blinks them off, stay off: the automatic turn-off counts as done, and the room is only lit again if the ordinary startup rules light it.
- Editing a virtual light's options reloads it. If its real lights are on, it adopts them as the startup rules would: an active follow window adopts them as `SCHEDULED`, an auto-off hold keeps them on without a timer, and otherwise they get a fresh timer, so a running timer restarts with the new timeout. With a **Match the schedule after a restart** choice, a follow-mode light found off inside its schedule window or on outside it is also turned on or off at that reload, as after a restart. A switch to or from a [settings preset](#what-a-switch-does) reloads the light in the same way.
- A timer [extended](#extending-the-timer) before the restart or reload still counts while the light is on: the fresh timer finishes no earlier than the extended end. After a crash the extended end may not have been saved, and then only the fresh timer runs.

**A manual off across a restart**

A light whose last change was a manual off stays off over presence it already had, as it would without the restart.

- An occupancy sensor still occupied lights it only when it dates the visit after the off, as a Virtual Occupancy Sensor or a combined one does with `last_on_time`. With another kind of sensor, or a visit whose start the sensor did not see, it stays off until the next visit, and a door first seen open at or after startup does not light it either.
- Any turn-on since the off ends this, and so does a Virtual Scheduled Light's schedule boundary, also one missed while Home Assistant was down, and it stays ended across later restarts (`manual_off_cleared`). With standby, the manual off holds for its window as described under [Standby](#standby).

**Schedule windows across a restart**

- **Follow mode** uses `schedule_window_start` as a marker: a boundary missed while Home Assistant was down is applied exactly once at startup, while a manual off mid-window is respected. A **Match the schedule after a restart** choice (see [Schedule modes](#schedule-modes)) turns on a light found off inside the window over that manual off, or turns off one found on outside the window. A schedule that is `unavailable` or missing when startup finishes is not a window end: the marker is kept until the schedule reads again. The marker belongs to the schedule that set it (`schedule_window_schedule`): an options edit that picks another schedule, or another schedule mode, drops it, and the light is adopted as it is instead of being turned off for a window end that never happened.
- **Gate modes** keep no window marker, so a gate-mode window that ended while Home Assistant was down is not applied at startup, even under **Gate and turn off**: a light still on is adopted like any other, with a fresh timer, and an on-period that going bright cut short is not ended, so the room going dark can still resume it.

**A real light that can't be read when startup finishes**

A real light that is still loading, `unavailable` or `unknown` when startup finishes is not taken to be off, so what the restart had to settle stays owed to it until it reports.

- If it reports lit, a missed follow-mode or *Turn off* schedule end turns it off (under an auto-off hold it stays on and the end applies when the hold releases), a missed *Switch state* end recalculates it, an interrupted warning restores its pre-warning brightness and color instead of mirroring the warning's, and an [extended](#extending-the-timer) timer finishes no earlier than its extended end. If it reports off there is nothing left to do.
- A turn-on in the meantime, or the next schedule window starting, replaces a missed end, so a light lit on purpose is never turned off by it; a turn-off does not.
- A turn-on or a turn-off in the meantime drops an extended end, and so does the end passing: that on-period is over.
- What is owed is kept in the saved attributes and survives another restart, with three exceptions. An extended end is forgotten: after a second restart that real light is adopted with a fresh timer. A missed *Switch state* end is forgotten in the same way. A warning restore is only kept while the virtual light is off: if another real light of the group was readable and has the virtual light on again, a second restart before the unreadable one loads leaves it at the warning's brightness and color, which the virtual light then reports, until the next command.

**A real light that loads late or comes back from `unavailable`**

A real light that loads late, or comes back from `unavailable` (a reboot, a power cut, an integration reload), as off or at brightness 0 is never taken for a manual off.

What it was before it went `unavailable`, and what was sent to it meanwhile, decide what happens, and only that real light is commanded.

- One that was on, or that missed a turn-on, and comes back off while the virtual light is on: it is sent the light's current brightness and color again (not the brightness it had before), and the running timer or warning carries on. The brightness and color are those the light shows once the select call has finished: an effect or warn stage that began meanwhile is sent, not the brightness and color from before it, and a stage that blinks the lights off is not relit.
- One that was off, with nothing sent to it meanwhile: nothing happens, also while the other real lights are on. An effect or warn stage that started while it was `unavailable` leaves it out.
- While the virtual light is off, nothing happens. A turn-on it missed is not sent once that on-period has ended.
- A real light that comes back on while the virtual light is on has its brightness and color mirrored without restarting the timer. While the virtual light is off it turns the light on with a fresh timer, also after a turn-off it missed: someone may have switched it on.
- A real light first seen after startup, or enabled again after its entry was disabled, has no earlier state: only what was sent to it since counts.
- A follow-mode real light is turned off when it boots lit outside its window (see [Schedule modes](#schedule-modes)), and at standby one that was on, or that comes back on, is sent the standby settings.
- A real light that comes back off and reports on by itself within 3 seconds is treated as one that came back on. An on that names a user, or that comes later, is a manual turn-on.

**Sensors and schedules that drop to `unavailable`**

Entities dropping to `unavailable`/`unknown` are never read as state changes, at any layer. Meanwhile the entity keeps doing what it last did: an occupancy or maintain occupancy sensor that was holding a light on keeps holding it, and a bright illuminance sensor that is reloading keeps the room dark.

- **Coming back from `unavailable`:** coming back to a different value is processed as a real event (except a real light, covered above). Coming back to the value the entity had before the outage is not an event: an occupancy sensor that comes back still occupied does not re-light a room that was turned off manually, and a schedule that comes back still `off` does not turn off a light that was turned on manually. That is also what happens when a virtual sensor or schedule reloads after its options are edited.
- **Changes during the outage:** a light turned on during the outage is still adopted by the occupancy or window that returns, and a start that the outage stopped (occupancy arriving while the gate was unreadable, or a gate lifting while the occupancy sensor was) is applied when it returns, unless the light was turned off manually after that.
- **A source sensor that stays unavailable** is handled by the occupancy sensor's *clear after unavailable* timeout, so a dead motion sensor can't hold lights on forever.
- **The one exception** is a Virtual Illuminance Sensor going from bright to `unavailable`: it holds through outages and so has no reading left (see below).

**Deleted or disabled entities**

An entity that is deleted or disabled while Home Assistant runs, in its entity settings or along with its config entry, can never report again, so it is treated as startup treats a missing one and not as an outage. An entity with no registry entry, such as a YAML template without a `unique_id`, gets 10 seconds to come back first, so reloading its integration changes nothing.

- **Keep-on entities, doors and occupancy:** a keep-on entity stops holding, an **Open & close** door counts as closed, and an occupancy or maintain occupancy sensor counts as clear. A light it was holding gets a fresh timer, unless other presence still holds it; a sensor that comes back is read again as when first seen.
- **Real lights:** one that is deleted or disabled no longer counts as possibly on: turning the remaining real lights off turns the virtual light off, and when the only lit real light is deleted or disabled, the virtual light reports off without recording a manual off or commanding the others. A disabled real light is owed nothing after a restart either.
- **Schedules:** one that is deleted or disabled stays as described above: no window end.
- **Illuminance:** a sensor that is deleted or disabled counts as dark, as does one that goes from bright to `unavailable` (its source deleted, disabled or changed to one that has not reported): an occupied room that it kept dark lights, and an on-period that going bright cut short resumes, as when the room goes dark. The placeholder that a reloading illuminance entry writes for a moment does neither.

**Changed entity IDs**

Changing an entity ID in Home Assistant's entity settings is followed. Every entry that references the entity (as a real light, sensor, schedule, door, keep-on entity, select, button or target light) is rewritten to the new entity ID as soon as the entity reports under it, or after 10 seconds if it does not, and reloads like after an options edit.

- The change is not taken for something happening in the room: a light turned off manually stays off, presence that was already there is not a new visit, an occupancy sensor whose source's entity ID changed keeps its running visit, and a follow-mode window marker or a Virtual Scheduled Light's active settings stay with the schedule under its new entity ID.
- A virtual entity or Auto-off switch whose own entity ID is changed keeps its state as well: an Auto-off switch that is off stays off, and a light, sensor or schedule carries on from what it knew, as it does through a reload.
- Entity IDs are followed while Home Assistant runs with at least one MoLight entry loaded.
- A [turn-on or turn-off trigger](#triggers) is not rewritten: as in an automation, it keeps the entity ID it was built with.

## Virtual Scheduled Light

A Virtual Scheduled Light controls the same kinds of real lights and has the same automation settings as a regular Virtual Light, but stores two complete settings sets. The chosen MoLight schedule (a Virtual Schedule Sensor or a Virtual Combined Schedule Sensor) selects **outside-schedule settings** while it is off and **inside-schedule settings** while it is on. This can change the timeout, the occupancy, maintain occupancy, illuminance and door sensors, what turns the light on for occupancy, the keep-on entities, auto-on brightness and color, transitions, warnings, and the generic turn-on selection. The inside-schedule settings can also stay at a [standby](#standby) brightness instead of turning off.

Creation uses three main forms:

1. Choose the name, lights, required schedule sensor, what happens when that schedule ends, and optional Entity ID:

   | Field | Description |
   |---|---|
   | **Lights to control** | As for a regular Virtual Light |
   | **Schedule sensor** | A Virtual Schedule Sensor or a Virtual Combined Schedule Sensor; `off` selects the outside-schedule settings, `on` the inside-schedule settings |
   | **At schedule end** | What the `on → off` boundary does to a light that is still on: **Keep state** (the default), **Switch state** or **Turn off**, described below |
   | **Settings presets** *(optional)* | As for a regular Virtual Light |
   | **Entity ID** *(optional)* | See [Choosing the entity ID](README.md#choosing-the-entity-id) |

2. Configure the outside-schedule settings.
3. Configure the inside-schedule settings, initially copied from the completed outside-schedule settings.

If either settings set uses a turn-on selection entity, its usual turn-on selection step appears immediately after that settings form. Editing uses the same sequence, but preserves the two saved settings sets independently.

Crossing the schedule boundary in either direction switches which settings are used and immediately re-checks the light against the newly active settings: its sensors are re-checked, a newly selected occupied occupancy sensor or a held-open **Open & close** door can turn an off light on, a newly selected illuminance sensor that is bright in **Control** mode forces an on light off, and newly selected keep-on entities are picked up. The start boundary (`off → on`) always does exactly this. Only the end boundary (`on → off`) is configurable, through **At schedule end**, which has the same three choices as a regular Virtual Light's Gate modes (see [Schedule modes](#schedule-modes)):

- **Keep state** (the default) makes the window end behave exactly like the start. The only thing it preserves is a timer or warning already running, which keeps its original duration and finish time; if the old settings held the light but the new settings do not, a fresh timer starts.
- **Switch state** differs from **Keep state** in that one respect only: on the `on → off` boundary it recalculates an already-on light's running state and timer from the outside settings.
  - An off warning sequence still running is canceled first and the pre-warning brightness and color restored.
  - Bright outside illuminance in **Control** mode forces the light off; an occupied occupancy or maintain occupancy sensor, or an **Open & close** door, adopts it as `OCCUPIED`.
  - Otherwise the remaining time is calculated from the outside occupancy and maintain occupancy sensors' `latest_occupied_time`. With no occupancy or maintain occupancy sensor set, or with no usable `latest_occupied_time`, the outside settings receive a fresh timer. If the resulting finish time has already passed, the outside settings' off warning sequence and automatic turn-off settings apply immediately. A light whose timer was [extended](#extending-the-timer) stays on at least until its extended end in either case.
  - While Auto-off is held, the state is still recalculated but its timer or off is suppressed; releasing the hold follows the normal hold-release rules, including a fresh timer when no other current rule keeps or turns the light off.
  - A window end missed during a restart is caught up exactly once at startup, with the same recalculation.
- **Turn off** uses the inside settings' auto-off transition as the light switches to the outside settings.
  - This automatic turn-off respects Auto-off and the newly active outside settings' keep-on entities; a pending schedule end off is applied when the hold releases (unless the light is turned off first, which discards it), and a boundary missed during a restart is caught up exactly once.
  - A light that is already off at the boundary simply takes the outside settings' sensor check like the other **At schedule end** choices, while a light the boundary turned off stays off until the outside settings' next sensor edge.
  - Manual and automatic operation under the outside settings remain allowed.

Attributes and restarts:

- `active_settings` reports `outside_schedule` or `inside_schedule`.
- `schedule_end_off_pending` reports whether a schedule end off is pending an auto-off hold's release. Changing **At schedule end** away from *Turn off* drops a pending schedule end off; changing the schedule does not, because the off was already observed and still applies when the hold releases.
- `active_settings_schedule` records the schedule those came from, so a missed window end is only caught up after a restart when the same schedule is still selected.
- **Which settings a restart uses:** a valid schedule state wins. On a first start with no readable state, outside-schedule settings are used. While that same schedule is unavailable or unknown, its last restored choice is kept; after changing to an unavailable schedule, outside-schedule settings are used until it reports a valid state.
- **A deleted schedule entry:** the reference is removed, outside-schedule settings are used, and the light remains manually usable until a new schedule is chosen in **Configure**.

A Virtual Scheduled Light does not include a separate follow mode. Create it through the normal **Add entry** flow or convert an existing regular Virtual Light whose Schedule mode is a Gate mode through **Convert virtual lights**. Bulk discovery and **Assign a sensor to several lights** do not directly create or modify Virtual Scheduled Lights.

### Standby

The inside-schedule settings have one extra, collapsed section: **Standby**. Setting a **standby brightness** (and optionally a standby color temperature or color) makes the light stay at that brightness instead of turning off while the inside settings are active.

Take a porch with a dusk-to-dawn schedule, standby at 1%, auto-on at 100%, a 30 s timeout, and **At schedule end** set to *Turn off*: it glows at 1% all night, is raised to 100% when someone walks up, drops back to 1% 30 s after they leave, and turns off at dawn.

| Field | Description |
|---|---|
| **Standby brightness** *(optional)* | Setting it turns standby on. Range 1 to 100 % |
| **Standby color mode** *(optional)* | Like the **Auto-on color mode** field: picks the standby color temperature, the standby color, or **None** (which also clears a previously set standby color) |
| **Standby color temperature** *(optional)* | White color temperature at standby, for members that support it. Requires a standby brightness. Range 2000 to 6500 K |
| **Standby color** *(optional)* | RGB color at standby, for members that can show it. Requires a standby brightness |

To turn standby off again, clear the standby brightness and set the **Standby color mode** field to **None**: the form rejects a standby color without a brightness.

- **Coming on:** an off light comes on at standby when it switches to the inside settings (the schedule starting, or startup inside it), with the auto-on transition and the turn-on selection. A light that is already on keeps its brightness, and its running timer finishes at standby.
- **Raising and dropping back:** occupancy and the door raise the light to the auto-on brightness and color like any automatic turn-on (the maintain occupancy sensor only holds a raised light). When the timer finishes, the effect and warn stages run as usual, and their last step drops to standby with the auto-off transition instead of turning off.
  - Set the auto-on brightness above the standby brightness: with it left blank, occupancy and the door hold the light but send no higher brightness, so it stays where standby put it, and a blank auto-on color likewise leaves the standby color.
  - A standby with no color of its own puts back the color the light had before a colored effect or warn stage.
  - A false detection drops back to standby after the short false-detection off delay.
- **Manual control:** the configured standby brightness is the only brightness the light stays at.
  - A manual off turns standby off until the next schedule boundary, so occupancy then ends its visits in off. A window that starts as the last one ends is a boundary too, as is midnight for an all-day (00:00 → 00:00) schedule, though the schedule stays `on`, and so is a window that started while the schedule was `unavailable`; a Virtual Combined Schedule Sensor joins touching windows into one, so its join is not.
  - A manual turn-on rejoins standby, also while someone's presence has it raised, as does a physical dim or recolor of the raised light, and a restart keeps that.
  - Dimming or recoloring a light at standby starts the turn-off timer, which returns it to standby.
  - Turning a light at standby on without a brightness, as a voice assistant, a Virtual Remote's **Turn on** or a script often does, raises it to the auto-on brightness and color as presence would (keeping a color the turn-on names), and the turn-off timer then drops it back to standby.
- **Illuminance:** in **Gate only** mode, a bright reading only blocks the raise above standby. In **Control** mode, it also keeps standby off: bright turns the light off, and going dark inside the schedule window brings standby back (or the auto-on brightness, if someone is present). A raised on-period that going bright cut short resumes at the auto-on brightness for the time it had left, as it does without standby, and a maintain occupancy sensor that is still on holds it there.
- **Holding auto-off:** a hold keeps the light at its current brightness. Releasing it starts a fresh timer, which finishes at standby; a light already at standby simply stays there.
- **The window end:** standby has no timer of its own, so **At schedule end** decides.
  - *Turn off* turns it off.
  - *Keep state* starts the outside settings' turn-off timer from the boundary: with a 5-minute outside timeout and a window ending at 07:30, a light at standby turns off at 07:35. Like any timer, it resumes until that same 07:35 if going bright in illuminance **Control** mode turns the light off and it goes dark again before then, whatever the outside occupancy and maintain occupancy sensors' `latest_occupied_time` says and also after a restart, and a false detection does not cut it short.
  - *Switch state* recalculates from the outside occupancy and maintain occupancy sensors' `latest_occupied_time`, so if the last motion was at 03:00 the light turns off at 07:30.
  - A light that someone's presence is holding at the auto-on brightness is treated like any other on light: *Turn off* turns it off (unless Auto-off or an outside keep-on entity holds it), while *Keep state* and *Switch state* keep it on until they leave only if the outside settings watch a sensor that still sees them; otherwise the outside timer runs.
- **Restarts and members back from `unavailable`:** a light at standby before a restart goes back to standby (an edited standby brightness applies then), a manual off inside the same schedule window is respected (a restart in a later window brings standby back), and a member back from `unavailable` that was on, or that comes back on, is sent the standby settings again, while one that was off and comes back off stays off. The manual off also stands against someone still there, by the same rule as any [manual off across a restart](#restarts-and-unavailability).

## Virtual Light Preset

A Virtual Light Preset is a complete set of a light's settings that the light can switch to with one pick, and back again, without entering anything twice. A driveway light can follow the decorative lights' schedule in December and go back to its own settings in January (see [Example 16](EXAMPLES.md#example-16-holiday-decorations-on-the-driveway-light-virtual-light-preset)).

A preset holds everything a Virtual Light or a Virtual Scheduled Light has, except its name, its lights and its entity ID. It has no entities of its own. It has nothing to do with **Preset 1** and **Preset 2** of a Virtual Remote, which are a brightness and a color, or with the presets of a WLED strip.

### Making a settings preset

Choose **Virtual Light Preset** under **Add entry → Create a single entity**. Its forms are:

1. **Kind of light**: whether the preset has the settings of a Virtual Light or of a Virtual Scheduled Light. A light of either kind can use it. The kind cannot be changed later.
2. **Start from the settings of** *(optional)*: a light of that kind whose settings fill in the next forms, for you to change. They are the light's own settings, even while it uses a preset, without its name, lights, auto-on brightness, auto-on color and turn-on selection. They are copied, so a later change to the light does not change the preset. This page is skipped when there is no light of that kind.
3. The forms of that kind of light: one for a [Virtual Light](#virtual-light), three for a [Virtual Scheduled Light](#virtual-scheduled-light). The **Name** is the option you pick on a light. Two presets cannot have the same name, capital letters make no difference, and **Own settings** is taken.

The forms check a preset's settings as they check a light's, with one exception: a brightness, color or transition that a light cannot show is accepted, since several lights can share the preset. A light that cannot show it comes on without it.

### Offering it on a light

A light's **Settings presets** field lists every Virtual Light Preset. Choose those that this light can switch to. The light then has a **Settings Preset select entity**, named `<name> Settings Preset` (`select.<name>_settings_preset`), on its [device](#devices). Its options are:

| Option | Settings the light uses |
|---|---|
| **Own settings** (`own_settings` in an automation) | The light's own settings, those in its own form. The default |
| The name of a preset | That preset's |

- A switch never changes the light's own settings. The light's **Configure** always edits those, and while the light uses a preset it says which one.
- A restart keeps the choice.
- While a light uses a preset, it works as the preset's kind of light. A regular Virtual Light that uses a Virtual Scheduled Light's settings has `active_settings`, for example, and can have a standby.
- A light cannot offer a preset whose keep-on entities would keep it on for good: the light itself, its Auto-off switch, one of its lights, or a light or group that is on whenever it is. The forms reject this, whether you change the light or the preset.
- Clear the field to take the presets off the light. It then uses its own settings, and the select entity is removed.

An automation switches with Home Assistant's own action:

```yaml
action: select.select_option
target:
  entity_id: select.driveway_settings_preset
data:
  option: Decorative      # own_settings to go back
```

- The action finishes once the light uses the new settings, so the next action can turn the light on with them.
- Picking the option that is already chosen does nothing. A running timer is not restarted.
- The option is the preset's name. After renaming a preset, change the name in every automation that picks it.

### What a switch does

A switch takes effect at once, and does what saving the light's **Configure** form with the new settings would do (see [Restarts and unavailability](#restarts-and-unavailability)).

Switching to the settings of a **Virtual Light**:

| New settings | The light is off | The light is on |
|---|---|---|
| **Follow** schedule, inside its window | Turns on | Stays on until the window ends |
| **Follow** schedule, outside its window | Stays off | Stays on, with a fresh timer if there is a timeout. Turns off if **Match the schedule after a restart** covers outside the window |
| No **Follow** schedule | Stays off | Stays on, with a fresh timer if there is a timeout |

Switching to the settings of a **Virtual Scheduled Light**:

| The light is off | The light is on |
|---|---|
| Stays off, or turns on at [standby](#standby) if the settings now active have one | Stays on, with a fresh timer if the settings now active have a timeout. Those are the inside- or outside-schedule settings, by the new schedule's state. **At schedule end** is not applied, even when the old schedule was on and the new one is off |

In both tables, the sensors of the new settings count as they do at startup. One that is occupied can turn the light on, or keep it on without a timer.

- **A manual off** does not last through a switch to a **Follow** schedule inside its window, or to a standby: the light turns on. The exception is a light whose settings already followed that same schedule, or already had a standby on it. It stays off, unless **Match the schedule after a restart** in the new settings covers inside the window. Another schedule whose window starts at the same moment is not the same schedule.
- **An auto-off hold and an [extended](#extending-the-timer) timer** carry over.
- **During the off warning,** a light that is dimmed first gets back its brightness from before the warning, then does what the new settings say. One that has blinked fully off counts as off.
- **At standby,** the light counts as on, at the standby brightness:

| Switching at standby to | What the light does |
|---|---|
| The same schedule, with a standby | Goes to the new standby brightness |
| Another schedule that is on, with a standby | Keeps the old standby brightness for a fresh timer, then goes to the new one |
| A timeout, without a standby | Keeps the standby brightness for a fresh timer, then turns off |
| **Follow**, outside its window, with **Match the schedule after a restart** covering that | Turns off |
| **Follow**, inside its window, or no timeout | Stays dim, at the standby brightness, until the window ends or for good. Turn it on with the brightness you want |

### Brightness, color and turn-on selection

These stay the light's own unless the preset sets them, so lights that look different can share one preset. They are three groups: the auto-on brightness, the auto-on color (a color temperature or a color), and the turn-on selection (its entities, option and option source entity). For each group, the preset's is used if it has one, and otherwise the light's own:

| The light's own settings | The preset | What fills a blank |
|---|---|---|
| Virtual Light | Virtual Light | The light's |
| Virtual Light | Virtual Scheduled Light | The light's, both inside and outside the schedule |
| Virtual Scheduled Light | Virtual Scheduled Light | Outside-schedule settings from the light's outside ones, inside from inside |
| Virtual Scheduled Light | Virtual Light | The light's inside-schedule settings |

A blank always means "use the light's". So a preset can give a light another auto-on brightness, but cannot take away the one it has.

### Editing, renaming and deleting a settings preset

- **Editing** applies at once to the lights that use the preset, as a switch does: one that is on gets a fresh timer. Lights that only offer it are left alone.
- **Renaming** changes the option on every light that offers it. Lights that use the preset keep using it.
- **Deleting** takes it off every light. Lights that used it go back to their own settings, and a light that offered no other preset loses its select entity.

## Virtual Remote

Drives lights from the buttons of a remote control: a Lutron Pico, an IKEA Bilresa, a HomeKit or Z-Wave scene controller, or any remote whose buttons Home Assistant exposes as `event` entities with one of the click spellings listed below. One entry replaces the pile of hand-written `automation:` blocks that dispatch on button events: pick the target lights, then bind each button's single and/or double click to an action.

> **Which integration provides the button matters.** A button only appears in the pickers once some integration exposes it as an `event` entity, and that integration's event types decide which clicks are possible. The same physical button can be exposed twice: Lutron Caséta Picos and keypads get `event` entities from Home Assistant's own `lutron_caseta` integration from 2026.11 (single clicks only, since every press is one `press_start`), and from the separate [lutron-caseta-events](https://github.com/jharris4/lutron-caseta-events) integration on any version (single and double clicks). Bind whichever entity has the clicks you need; existing bindings keep working when the other appears.

Each click calls `light.turn_on`, `light.turn_off` or `light.toggle`, so a bound click on a virtual light gets full **manual-control semantics**: it is never gated by darkness or a schedule window, it cancels a running off warning sequence (restoring the pre-warning brightness), and it restarts the turn-off timer. During that warning, **Brightness up** and **Brightness down** step from the pre-warning brightness, never below 1%, rather than from the effect or warn brightness the light shows. Targets are usually virtual lights, but any `light` entity works.

Each entry creates one diagnostic **`<name> Last Action` sensor**. Its state is the last action the remote executed: `turn_on`, `turn_off`, `toggle`, `brightness_up`, `brightness_down`, `preset_1` or `preset_2`. Its attributes are `button` (the event entity that fired), `click` (the resolved `single` or `double`), `event_type` (the raw event type) and `time` (when the action ran). It's the link between "a button fired" (visible on the source event entity) and "a light changed" (visible on the virtual light): watch it while setting up bindings to confirm they do what you meant, and check its logbook history to answer "why did that light turn on?". It deliberately starts `unknown` after a restart, since a pre-restart action shown as current would be misleading.

| Field | Description |
|---|---|
| **Lights to control** | The `light` entities every bound button drives (at least one is required) |
| **Brightness step** | Percent added/removed per brightness up/down click (default 10, range 1 to 50). Stepping up from off turns the lights on dim; stepping below the minimum turns them off, except on a virtual light in its off warning sequence, which stops at 1% |
| **Turn on / Turn off / Toggle** | Per action: the buttons whose **single click** and/or **double click** fire it. Toggle moves the lights together, as a light group does: if any is on it turns them all off, otherwise all on |
| **Turn on values** | Optional, in a collapsed section after Turn on: the same **brightness**, **Color mode**, **color temperature** and **color** fields as a preset. Left blank, Turn on turns the lights on as they were; set, every Turn on click applies them, to a light that is already on too, so a Pico's on button can go to 100% like a Caséta dimmer's |
| **Brightness up / Brightness down** | Same single/double pickers; each click steps the brightness once |
| **Preset 1 / Preset 2** | Same pickers, plus the values the preset applies: a **brightness** (1 to 100 %), and a **color temperature** (2000 to 6500 K) *or* a **color**; its **Color mode** field picks which one is used, and its **None** choice clears a previously set color. Left blank, the form rejects setting both. Think of the Pico's favorite button |

Each button may appear in several actions, as long as no *(button, click)* pair is bound twice, e.g. a Bilresa button whose single click toggles and whose double click turns on. The form requires at least one binding overall, and a preset with buttons but no values is rejected (it would just be a turn-on pretending to be a preset).

**How clicks are recognized.** Integrations spell "single click" differently, so the discriminating event is read per button from the event entity's `event_types`:

- Buttons that have `multi_press_1`/`multi_press_2` (Matter multi-press, e.g. the Bilresa): single = `multi_press_1`, double = `multi_press_2`. The `initial_press`/`short_release` parts of the same physical click never fire a binding twice.
- Zigbee2MQTT-style and Shelly Gen1 buttons with literal `single`/`double` map directly.
- HomeKit controller buttons have `single_press`/`double_press`, and native Lutron (RadioRA 2) keypad buttons `single_press`: single = `single_press`, double = `double_press`.
- Shelly Gen2 and later inputs have `single_push`/`double_push`; their `btn_down`/`btn_up` never fire a binding.
- Z-Wave scene controllers have `KeyPressed`/`KeyPressed2x`: single = `KeyPressed`, double = `KeyPressed2x`.
- SmartThings buttons have `pushed` with `double` and/or `pushed_2x`: single = `pushed`, double = `double`, or `pushed_2x` when the button doesn't have `double`.
- BTHome and Xiaomi BLE buttons have `press`/`double_press`: single = `press`, double = `double_press`. SwitchBot, Govee BLE and native Lutron raise/lower buttons have `press` alone.
- Tuya scene switches have `click`/`double_click`: single = `click`, double = `double_click`. Their `press` is a long press, so it never fires a binding.
- Lutron Caséta buttons (via [lutron-caseta-events](https://github.com/jharris4/lutron-caseta-events)) have `press`/`multi_tap`: single = `press`, double = `multi_tap`. Note classic Caséta bridges may never report multi-taps; a double-click binding is accepted but only fires if the bridge does.
- Buttons using Home Assistant's standard button events (Lutron Caséta Picos and keypads from Home Assistant 2026.11, Zigbee remotes on ZHA from 2026.12, and other integrations as they adopt them): single = `single_press`, or `press_start` on a button without it, or `press_end` on a button with neither. Double = `multi_press` with a press count of 2. `press_start` fires when the button goes down, so a long press fires it once too. The long-press events never fire a binding.
- ISY buttons can't be bound yet: one ISY button entity fires the same event for the top and the bottom of a paddle, so the form rejects it.
- Hue-style buttons (and Matter without multi-press): single = `short_release`, falling back to `initial_press` for buttons that have nothing better (low in priority because it also precedes a long press).

Long, held and triple presses never fire a binding. A click whose spelling a button doesn't have is rejected at setup (a rotary dial or a doorbell has no single click), while a button with no event types yet (one Home Assistant has never loaded) is accepted, and its binding runs whenever the button fires a matching event.

Two things worth knowing:

- On a multi-press-capable button, the device only confirms a *single* click after its multi-press wait (~half a second) ends, so single clicks on a Bilresa have inherent latency. That's a device property, not something software can fix; Pico clicks are instant.
- A button's first sighting after startup, and its coming back from `unavailable`, both carry the last (stale) event and are never replayed as a fresh click. A click made since the button went unavailable still counts, even when it arrives together with the button coming back. The guards you'd otherwise write as `trigger.from_state` template conditions are built in.

Deleting a virtual light removes it from every remote's target lights, like any other reference. For worked examples (a 5-button Pico and a 2-button Bilresa), see [EXAMPLES.md](EXAMPLES.md).

## Devices

Each virtual light, sensor, schedule and remote has a Home Assistant device, which puts its entities on one page: a light with its Auto-off switch, its Events entity and, if it offers a [settings preset](#virtual-light-preset), its Settings Preset select entity, or an occupancy sensor with its Events entity. An illuminance sensor, a schedule sensor and a remote have one entity each. A Virtual Light Preset has no entity and no device.

- **Area:** a new device starts in the area of its real light, its source sensor or, for a remote, its buttons. With several of them, it gets an area only when all are in the same one. A group without an area counts as the entities in it. A schedule's device starts without an area. To change the area later, set it on the device, not on the light or sensor. All of the device's entities are in that area, except one with an area of its own.
- **Actions and dashboards:** Home Assistant treats the Auto-off switch and the Settings Preset select entity as configuration entities, and the Events entity and a remote's Last Action sensor as diagnostic ones. An action or trigger aimed at an area or a device leaves them out, so turning a whole room off leaves its Auto-off switches on. The dashboards that Home Assistant generates leave them out too, and a new Auto-off switch or Settings Preset select entity is not exposed to Assist by default. To use one of them in an action, a trigger or a dashboard, pick the entity itself.
- **Name:** the device has the name from the entry's form, and the light or sensor shows that name. A remote's sensor shows it in front of "Last Action". To rename the light or sensor in Home Assistant, rename its device: the names of its other entities follow. A device that you renamed there keeps that name when the **Name** field changes.
- **Updating from 2.2.0 or earlier:** the area of each light, sensor and schedule moves to its device once, at the first start, and so does a name that you gave it in Home Assistant. A Last Action sensor hands over its area only, and keeps its name. An entity without an area stays without one.

## Design notes

- MoLight tells its own commands' echoes from physical changes by comparing each real light's report with what it asked for, not by Home Assistant's context alone. Home Assistant reuses a MoLight command's context on the virtual light's member light for five seconds, so a wall switch or dimmer used in that window would otherwise look like MoLight's own echo. A report that contradicts the command is treated as human activity, while power-first replies (on or off first, then brightness or color), stepwise, quantized, or color-converted replies are still recognized as echoes while the command settles.
  - **Slow bulbs:** a full reply is recognized up to 30 s later unless it names a user or an automation (a command of theirs to the real light), also when MoLight has sent a newer command in the meantime, unless that command switched the light the other way: then only a report within a few seconds of the earlier command still counts.
  - **Long fades:** a fade longer than those five seconds reports its later steps under contexts of the real light's own, which still count while they move something that MoLight asked for toward its target, and a fade to off may report lower brightness on its way. A dim toward the target partway through a fade can't be told from one of its steps.
  - **Bulbs that report power first** may show the brightness and color they remembered rather than where their fade is. So when a turn-on carried a transition, a real light's first report after off neither answers the command nor serves as the echo anchor for the step after it, for the fade's length from that report, and a turn-on that named no brightness ends where such a bulb says it came on. Once the fade has run its length, or after a turn-on that carried no transition, a lower brightness is a physical dim.
  - **Answers in the light's own terms:** a color temperature outside a real light's range comes back as the nearest one it has, and a light with a color temperature but no color answers a color with the color temperature Home Assistant picks for it.
  - **Colors partway through a fade:** a color is a step of that fade when it lies on the way from the previous color to the requested one, whether the light blends round the hue wheel or straight through RGB or CIE xy, which passes through paler colors between far-apart hues. A color that backs away from the request, or lies beside the way there, is a recolor.
- Each virtual entity is its own config entry, so they can be created, edited, and deleted independently. A Virtual Remote mostly references button event entities and target lights; its only entity is the diagnostic Last Action sensor.
- Deleting an entry removes references to its entities from the entries that survive it, so a light whose schedule sensor is deleted loses the reference instead of keeping a gate that can never open. References are stored as entity IDs, so an entity ID changed in Home Assistant is rewritten in every entry that uses it, for the same reason. A form left open meanwhile does not undo either: it rejects an entity deleted since it opened, and saves one whose entity ID changed under the new one.
- The `turn_off_timeout >= occupancy_timeout` constraint is validated in both directions: creating/editing a light checks its occupancy sensor and maintain occupancy sensor (including through a combined sensor), and raising a sensor's occupancy timeout checks every light and Virtual Light Preset that depends on it.
- Settings that no chosen light could apply are rejected at the form rather than stored and silently ignored: a transition when none of the lights can fade, a color temperature or a color when none can show one, a brightness when none of them dim (an effect brightness of `0` is exempt, since a blink fully off is sent as a plain turn-off, which every light can do). One capable light is enough (mixed groups are the point), and a light that hasn't reported its capabilities yet is never taken as proof, so the check can't reject a setting on incomplete information.
- Reference graphs stay sane by construction:
  - an occupancy sensor can't wrap another MoLight occupancy sensor;
  - a combined sensor can't reference itself or form a cycle through other combined sensors, and a constituent can't be both a trigger and a maintain sensor;
  - a schedule's source can't be a group that leads back to the schedule;
  - a virtual light can't include itself or a virtual light or Home Assistant light group that includes it;
  - a light belongs to one virtual light (a light group counting as the lights it contains, so the virtual light that has a light is added instead of the light);
  - a virtual light's keep-on entities can't be its own light, its Auto-off switch, or a light or group that is on whenever it is.
- Once an entry's options have been edited, the options fully replace the original data (so cleared optional fields stay cleared).
