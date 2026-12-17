# MoLight configuration examples

MoLight is configured entirely from the UI, so these examples show the actual field values you'd type for common scenarios, from the simplest case to lights that use most of their settings.

## How to use these examples

- Each example is a list of entries to create, in the order shown: a light can only reference a sensor that already exists.
- For each entry, go to **Settings → Devices & Services → MoLight → Add entry → Create a single entity**, pick the type named in the entry's bold heading, and fill in the fields listed. The `# comments` explain the choices.
- Fields that aren't listed keep their defaults. Some sit in collapsed sections of the form (**Advanced** on the sensor forms; **Turn-on & turn-off behavior**, **Off warning sequence** and **Advanced** on the light forms); expand a section to find its fields.
- Every create form starts with a **Name**, which the entity ID derives from. All but the Virtual Remote's and the Virtual Light Preset's also offer an optional **Entity ID** field, the last one on the form that asks for the name, to pin the entity ID yourself.
- Entity IDs such as `light.hallway_real` stand for your own entities.

The examples build on each other:

1. [Just a turn-off timer](#example-1-just-a-turn-off-timer-the-simplest-case): no sensors at all
2. [Simple occupancy](#example-2-simple-occupancy-case): one motion sensor
3. [Living room](#example-3-living-room-most-settings-together): occupancy + maintain + illuminance + an off warning sequence + a turn-on selection
4. [Porch light](#example-4-porch-light-schedule-follow-mode): a schedule window
5. [Home-only lighting](#example-5-home-only-lighting-inverted-binary-sensor-schedule): an inverted schedule derived from an away-mode binary sensor
6. [Stairs night light](#example-6-stairs-night-light-gate-and-keep-state): a schedule that gates motion without cutting a timer short
7. [Storage room light](#example-7-storage-room-light-door-sensor): a door/contact sensor
8. [Upstairs hallway night light](#example-8-upstairs-hallway-night-light-virtual-scheduled-light): different settings inside and outside a schedule
9. [Pico remote](#example-9-pico-remote-for-the-closet-light-virtual-remote): remote buttons instead of automations
10. [Bilresa remote](#example-10-bilresa-two-button-remote-single-vs-double-click): single vs. double clicks
11. [Bedside lamp](#example-11-bedside-lamp-morning-and-evening-virtual-combined-schedule-sensor): two windows combined into one schedule
12. [Back porch light with standby](#example-12-back-porch-light-with-standby-virtual-scheduled-light): a dim glow all night that brightens on motion
13. [Open-plan kitchen](#example-13-open-plan-kitchen-virtual-combined-occupancy-sensor): two motion sensors and an mmWave sensor merged into one occupancy signal
14. [TV hold](#example-14-tv-hold-template-helper-as-a-keep-on-entity): a media player keeps the lights on through a Home Assistant Template helper
15. [Porch light and the back door lock](#example-15-porch-light-and-the-back-door-lock-turn-on-and-turn-off-triggers): a lock turns the light on and off through Home Assistant triggers
16. [Holiday decorations](#example-16-holiday-decorations-on-the-driveway-light-virtual-light-preset): a light that changes jobs for the season, switched over and back by an automation

See [REFERENCE.md](REFERENCE.md) for the full field reference.

---

### Example 1: Just a turn-off timer (the simplest case)

No sensors at all: a virtual light that turns its lights off a set time after they come on. Great for a closet, pantry, or garage where you just want "never left on all day." One entry.

**Virtual Light**

```text
Name:              Pantry                       # → light.pantry
Lights to control: light.pantry_real            # the real light it controls
Turn-off timeout:  300                          # off 5 min after it's turned on
```

Turn it on (app, voice, or wall switch) → 5 minutes later it turns itself off. That's the whole thing.

---

### Example 2: Simple occupancy case

One motion sensor, lights off a bit after you leave. Two entries.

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

> Note the check: **Turn-off timeout (60) must be at least the occupancy timeout (30)**. MoLight enforces this both ways.

---

### Example 3: Living room (most settings together)

Motion for triggering, an mmWave sensor to *hold* while you sit still, only when it's dark, and an off warning sequence before it drops you into darkness.

**1. Virtual Occupancy Sensor**: the *trigger* (regular PIR)

```text
Name:               Living Occupancy           # → binary_sensor.living_occupancy
Source sensor:      binary_sensor.living_motion
Occupancy timeout:  30
```

**2. Virtual Occupancy Sensor**: the mmWave, used only to *maintain*

```text
Name:               Living Presence            # → binary_sensor.living_presence
Source sensor:      binary_sensor.living_mmwave
Occupancy timeout:  120
```

(mmWave is too twitchy to *start* occupancy, but perfect for keeping the room lit while you're still.)

**3. Virtual Illuminance Sensor**

```text
Name:           Living Dark Enough             # → binary_sensor.living_dark_enough
Source sensor:  sensor.living_lux
Threshold:      40
Hysteresis:     10     # bright at 50lx, dark below 30lx; stops flapping
```

**4. Virtual Light**

```text
Name:                   Living Room            # → light.living_room
Lights to control:      light.living_lamps
Turn-off timeout:       180
Occupancy sensor:       binary_sensor.living_occupancy    # turns on & off
Maintain occupancy sensor: binary_sensor.living_presence  # only holds an on light on
Illuminance sensor:     binary_sensor.living_dark_enough
Illuminance mode:       Control   # dark gates turn-ons AND bright forces off
Auto-on brightness:     60        # automatic turn-ons come up at 60%; manual left alone
Turn-on selection entities: select.living_wled_preset
# The next two fields are asked on a second step after submitting this form:
Option source entity:      input_select.living_theme  # changed by calendar/automations
Fixed/fallback option:     Warm White Solid           # picked from WLED's offered options
Effect duration:         3        # 3s "about to turn off" effect stage...
Effect brightness:       0        # ...a blink fully off
Warn duration:           20       # then 20s at current brightness to re-trigger
Warn color:              255, 0, 0   # red: bulbs that can show color turn red for it
```

Behavior: motion + it's dark → lights on at 60%. Sit still → mmWave keeps them on even after the PIR clears. Leave → the turn-off timer starts only once **both** sensors are clear. Before turning off you get a quick blink, then a 20s warn stage to wave and cancel, shown in red on any color-capable bulb (brightness-only bulbs just hold their brightness). Get up during those 20 seconds and it's as if nothing happened: original brightness and color restored, no trace.

Each time MoLight turns the light on, the current value of `input_select.living_theme` is copied into the WLED preset select first. A Home Assistant automation can set that helper to a holiday, game-night, or everyday theme. If the helper is unavailable or its value is not one of WLED's current options, `Warm White Solid` is used instead. Want the same preset every time? Leave **Option source entity** blank, and `Warm White Solid` is used on every turn-on.

Set **Illuminance mode** to **Gate only** instead if your lux sensor can *see* the light's member lights (otherwise they'd oscillate).

---

### Example 4: Porch light (schedule follow-mode)

On at the later of 15 minutes before sunset and 21:00, off at 07:00. The schedule window is two sections on the form, **Window start** and **Window end**:

**1. Virtual Schedule Sensor**

```text
Name:          Porch Schedule                  # → binary_sensor.porch_schedule

Window start:
  Time:        21:00
  Sun event:   Sunset
  Sun offset:  -15         # minutes relative to the sun event
  Time vs. sun: Latest of the two   # whichever of time / sun is later wins

Window end:
  Time:        07:00       # (no sun event on this edge)
```

**2. Virtual Light**

```text
Name:            Porch                          # → light.porch
Lights to control: light.porch_real
Schedule sensor: binary_sensor.porch_schedule
Schedule mode:   Follow    # on at window start, off at window end
```

**Follow** = porch-light behavior; the schedule window owns the light but manual changes mid-window still stand. It gates nothing outside the window: add a motion sensor and it lights the porch at 2pm too. Use one of the **Gate** modes instead if occupancy should turn the light on *only inside* the window: **Gate and turn off** forces it off at the end (Example 5), **Gate and switch state** recalculates an on light from current conditions and the sensors' `latest_occupied_time`, and **Gate and keep state** lets it finish its timer (Example 6).

---

### Example 5: Home-only lighting (inverted binary sensor schedule)

Suppose a template or integration provides `binary_sensor.away_mode`: it is `on` while the house is away and `off` while someone is home. To let occupancy automate a light only while the house is home, show that sensor in MoLight's schedule picker and invert it.

**1. Virtual Schedule Sensor**. First choose **Binary sensor: mirror an existing sensor** as the schedule definition, then enter:

```text
Name:                 Home Schedule              # → binary_sensor.home_schedule
Source binary sensor: binary_sensor.away_mode
Invert output:        on                         # schedule on while away_mode is off
```

The resulting schedule is `on` while the source is `off` (home) and `off` while the source is `on` (away). If the source is missing, `unknown`, or `unavailable`, the schedule becomes unavailable; it is never inverted into a false `on`.

**2. Virtual Light**

```text
Name:              Entryway                      # → light.entryway
Lights to control: light.entryway_real
Turn-off timeout:  120
Occupancy sensor:  binary_sensor.entryway_occupancy
Schedule sensor:   binary_sensor.home_schedule
Schedule mode:     Gate and turn off
```

While someone is home, occupancy can turn the entryway light on normally. When away mode turns on, the inverted schedule turns off and **Gate and turn off** switches the light off. If the source becomes unavailable, the gate blocks new automatic turn-ons but does not treat the outage as a schedule end for a light that is already on.

---

### Example 6: Stairs night light (Gate and keep state)

Motion should light the stairs only at night, and the light must not go out on someone just because the clock reached 06:00. A schedule window plus a virtual light (the stairs' occupancy sensor is set up like Example 2's):

**1. Virtual Schedule Sensor**

```text
Name:          Night Window                     # → binary_sensor.night_window

Window start:
  Time:        22:00
Window end:
  Time:        06:00
```

**2. Virtual Light**

```text
Name:              Stairs                       # → light.stairs
Lights to control: light.stairs_real
Turn-off timeout:  300                          # 5 min after the stairs empty
Occupancy sensor:  binary_sensor.stairs_occupancy
Schedule sensor:   binary_sensor.night_window
Schedule mode:     Gate and keep state
```

Between 22:00 and 06:00 motion turns the light on and it goes off 5 minutes after the stairs empty; during the day motion does nothing (manual control always works). The mode only matters to a light that is still on when the schedule window ends. Someone walking in at 05:58 keeps the light until their timer finishes at about 06:03, exactly as it would mid-window, because the window ending changes nothing for a light already on. Compare the other two:

- **Gate and turn off** (Example 5) would switch the light off at 06:00, mid-stairs.
- **Gate and switch state** would recalculate the timer at 06:00 from the occupancy sensor's current state and `latest_occupied_time`, with much the same result here, but it also re-checks illuminance, so a room that is already bright at 06:00 (with an illuminance sensor in **Control** mode) goes off.

Two things every Gate mode does at 22:00 that are easy to miss: if someone is already on the stairs when the schedule window starts (the occupancy sensor is on and it's dark), the light turns on right then; and if the light is already on, that person holds it. The window start never turns a light off.

---

### Example 7: Storage room light (door sensor)

Open the storage room door → light on; close it → turn-off timer, then off. A single entry driven by a real door/contact sensor:

**Virtual Light**

```text
Name:              Storage Room                 # → light.storage_room
Lights to control: light.storage_room_real
Turn-off timeout:  120                          # timer starts once the door closes
Door sensor:       binary_sensor.storage_door   # a real contact sensor (on = open)
Door mode:         Open & close                 # on while open, timer starts when closed
```

Open the door and the light stays on the whole time it's open, with no timer while you're rummaging. Close it and the turn-off timer (the **Turn-off timeout**) starts.

- Pick **On open** instead if you only want the *opening* to turn the light on and then leave the turn-off timer to turn it off; closing is ignored. Handy for a door that may be left standing open, which would otherwise hold the light on.
- Add an **Illuminance sensor** and the door only lights the room when it's actually dark, exactly like occupancy, so no light is wasted opening a storage room in daylight. In **Open & close** mode, if the room goes dark while the door is still standing open, the light comes on then.
- In **Open & close** mode, closing the door **defers to presence**: if the light also references an occupancy sensor and it still sees someone (or a keep-on entity is holding auto-off), the lights stay on instead of dropping on a person who just shut the door behind them. With an illuminance sensor in **Control** mode, occupancy only counts while it's dark, as for turning the light on; in **Gate only** mode it holds the lit room whatever the reading.

---

### Example 8: Upstairs hallway night light (Virtual Scheduled Light)

Motion lights the upstairs hallway at full brightness during the day and evening, but at night it should come on dim and go off quickly. One **Virtual Scheduled Light** holds both settings sets; the schedule sensor decides which settings set is active. It also needs a Virtual Occupancy Sensor wrapping the upstairs motion sensor, set up like Example 2's. Then it's a schedule sensor and the light's three forms in a row:

**1. Virtual Schedule Sensor** (the "night" window)

```text
Name:          Night                             # → binary_sensor.night

Window start:
  Time:        23:00
Window end:
  Time:        06:30
```

**2. Virtual Scheduled Light** (shared form)

```text
Name:              Upstairs Hallway              # → light.upstairs_hallway
Lights to control: light.upstairs_hallway_real
Schedule sensor:   binary_sensor.night           # required; off = outside, on = inside
At schedule end:   Keep state: apply the outside settings and keep the running timer
```

**3. Outside-schedule settings** (daytime and evening, schedule *off*)

```text
Turn-off timeout:  300
Occupancy sensor:  binary_sensor.upstairs_hallway_occupancy
Auto-on brightness: 100
```

**4. Inside-schedule settings** (night, schedule *on*; the form opens prefilled with the values you just entered, so only change what differs)

```text
Turn-off timeout:  60
Occupancy sensor:  binary_sensor.upstairs_hallway_occupancy
Auto-on brightness: 15
Auto-on color temperature: 2200                  # warm night light
```

At 23:00 the schedule turns on and the light silently switches to the inside settings; the next motion turns it on dim and warm for a minute. At 06:30 it switches back. Things worth knowing:

- With this example's **Keep state** choice and settings, ending the schedule does not change or force off a light that is already on: brightness and color only apply on the *next* automatic turn-on, and a timer already running keeps its original duration. Incoming settings with bright illuminance in **Control** mode can still force off under the normal rules.
- Choose **Switch state** to recalculate an on light's state and timer from the outside settings' current sensors, `latest_occupied_time` and 300-second timeout, or **Turn off** when the end of the night schedule window itself should be an automatic turn-off boundary.
- Every setting can differ inside and outside the schedule, not just brightness: sensors, illuminance mode, off warning sequence, transitions, keep-on entities and the turn-on selection. Leave the occupancy sensor out of one of them and motion simply does nothing there.
- The `active_settings` attribute (`outside_schedule` / `inside_schedule`) shows which settings set is active; **Configure** walks the same three forms again to edit either settings set.

---

### Example 9: Pico remote for the closet light (Virtual Remote)

A 5-button Pico (on / favorite / raise / lower / off) driving one light, all on single clicks. From Home Assistant 2026.11 the Caséta integration exposes each Pico button as an `event` entity on the Pico's device page; on older versions, or for double clicks, [lutron-caseta-events](https://github.com/jharris4/lutron-caseta-events) does the same:

**Virtual Remote**

```text
Name:               Closet Pico
Lights to control:  light.master_bedroom_closet   # a virtual light, or any light
Brightness step:    10

Turn on         → Single-click buttons:  event.closet_pico_on
Turn on values  → Brightness:            100   # the on button goes to full, like a Caséta dimmer's
Turn off        → Single-click buttons:  event.closet_pico_off
Brightness up   → Single-click buttons:  event.closet_pico_raise
Brightness down → Single-click buttons:  event.closet_pico_lower
Preset 1        → Single-click buttons:  event.closet_pico_stop   # the middle "favorite" button
                  Brightness:            60
```

The on button turns the light on at 100%; each raise/lower click steps the brightness by 10%; the favorite button jumps to 60%. Clicks count as *manual* control on a virtual light: they cancel a running off warning sequence and restart the turn-off timer, exactly like a dashboard tap.

---

### Example 10: Bilresa two-button remote (single vs. double click)

An IKEA Bilresa (Matter over Thread) has just two buttons, so single and double clicks carry different actions:

**Virtual Remote**

```text
Name:               Living Room Buttons
Lights to control:  light.living_room             # the Example 3 virtual light

Turn on         → Double-click buttons:  event.living_room_buttons_button_1
Turn off        → Double-click buttons:  event.living_room_buttons_button_2
Brightness up   → Single-click buttons:  event.living_room_buttons_button_1
Brightness down → Single-click buttons:  event.living_room_buttons_button_2
```

Single vs. double is read from each button's own event types (`multi_press_1` vs. `multi_press_2` on Matter multi-press buttons, `press` vs. `multi_tap` on Caséta buttons from lutron-caseta-events, `single_press` vs. `double_press` on HomeKit buttons), so there's nothing to configure, and binding a click to a button that can't do one is rejected with an error. One caveat inherent to multi-press hardware: the remote only confirms a *single* click after its multi-press wait ends, so single clicks respond with ~half a second of latency.

---

### Example 11: Bedside lamp, morning and evening (Virtual Combined Schedule Sensor)

On from 06:30 to 08:00 and again from sunset until 23:00. Each schedule window is its own schedule; a combined schedule joins them, and the lamp follows that. Far enough north that the summer sun sets after 23:00, the evening window is empty on those days and the lamp only comes on in the morning.

**1. Two Virtual Schedule Sensors**

```text
Name:          Bedside Morning                 # → binary_sensor.bedside_morning
Window start:
  Time:        06:30
Window end:
  Time:        08:00
```

```text
Name:          Bedside Evening                 # → binary_sensor.bedside_evening
Window start:
  Sun event:   Sunset
Window end:
  Time:        23:00
```

**2. Virtual Combined Schedule Sensor**

```text
Name:          Bedside Schedule                # → binary_sensor.bedside_schedule
Schedules:     binary_sensor.bedside_morning, binary_sensor.bedside_evening
Combine with:  Any                             # on while either window is on
```

**3. Virtual Light**

```text
Name:              Bedside                     # → light.bedside
Lights to control: light.bedside_real
Schedule sensor:   binary_sensor.bedside_schedule
Schedule mode:     Follow
```

Each schedule window is a separate follow window: turn the lamp off at 07:00 and it stays off until the evening window starts, then comes on as usual. For weekday mornings only, wrap a workday sensor in a binary sensor schedule (as in Example 5), combine it with the morning window using **All**, and use that combined schedule in place of **Bedside Morning** above.

---

### Example 12: Back porch light with standby (Virtual Scheduled Light)

Through Example 4's schedule window the back porch glows at 1% and warm, is raised to full brightness when someone walks up, and drops back to 1% 30 s after they leave. At 07:00 it turns off. It reuses Example 4's schedule sensor, since one sensor can feed many lights. It also needs a Virtual Occupancy Sensor wrapping the back porch motion sensor, set up like Example 2's with an occupancy timeout of 30 or less.

**1. Virtual Scheduled Light** (shared form)

```text
Name:              Back Porch                    # → light.back_porch
Lights to control: light.back_porch_real
Schedule sensor:   binary_sensor.porch_schedule  # from Example 4
At schedule end:   Turn off: turn off with the inside settings, then apply the outside settings
```

**2. Outside-schedule settings** (daytime, schedule *off*)

```text
Turn-off timeout:  300        # a daytime manual on goes off after 5 minutes
```

**3. Inside-schedule settings** (night, schedule *on*)

```text
Turn-off timeout:   30
Occupancy sensor:   binary_sensor.back_porch_occupancy
Auto-on brightness: 100

Standby:                                         # collapsed section; expand it
  Standby brightness:        1
  Standby color mode:        Color temperature
  Standby color temperature: 2200
```

With no occupancy sensor in the outside settings, motion does nothing in the daytime. Things worth knowing:

- Set the auto-on brightness above the standby brightness. If it's left blank, motion holds the light at standby without brightening it.
- Switching the back porch off manually turns standby off for the rest of the schedule window, so it stays off and visitors bring it up to 100% and then back to off. Turning it back on rejoins standby, and the next window starts with standby again.
- For no standby, clear **Standby brightness** and set the **Standby color mode** field to *None*. The form rejects a standby color without a brightness.
- See the [reference](REFERENCE.md#standby) for how standby works with illuminance, auto-off holds, the other **At schedule end** choices, and restarts.

---

### Example 13: Open-plan kitchen (Virtual Combined Occupancy Sensor)

One room, two PIRs that each cover half of it, and an mmWave sensor over the table. Instead of having the light reference three sensors, merge them into one occupancy signal that any light can use. Four entries, plus the regular Virtual Light.

**1. to 3. Virtual Occupancy Sensor**: one per real sensor, as in Example 2

```text
Name:               Kitchen Motion A           # → binary_sensor.kitchen_motion_a
Source sensor:      binary_sensor.kitchen_pir_a
Occupancy timeout:  30

Name:               Kitchen Motion B           # → binary_sensor.kitchen_motion_b
Source sensor:      binary_sensor.kitchen_pir_b
Occupancy timeout:  30

Name:               Kitchen Table Presence     # → binary_sensor.kitchen_table_presence
Source sensor:      binary_sensor.kitchen_mmwave
Occupancy timeout:  120
```

**4. Virtual Combined Occupancy Sensor**

```text
Name:              Kitchen Occupancy           # → binary_sensor.kitchen_occupancy
Trigger sensors:   binary_sensor.kitchen_motion_a, binary_sensor.kitchen_motion_b
Maintain sensors:  binary_sensor.kitchen_table_presence   # extends occupancy, never starts it
```

**5. Virtual Light**

```text
Name:              Kitchen                     # → light.kitchen
Lights to control: light.kitchen_real
Turn-off timeout:  180                         # must be >= 120, the largest constituent timeout
Occupancy sensor:  binary_sensor.kitchen_occupancy
```

Either PIR starts occupancy; someone sitting at the table extends it after both PIRs clear; the turn-off timer starts once every constituent is clear, anchored to the latest `latest_occupied_time` of the three, so each sensor's occupancy timeout is respected.

Compare Example 3, which puts the mmWave on the light as its **Maintain occupancy sensor** instead. The difference shows for a light turned on manually: a light's maintain occupancy sensor holds it however it was lit, while a combined sensor's maintain sensors only extend occupancy that a trigger sensor started, so here the mmWave alone never keeps a manually lit room on. Use the combined sensor when several lights should share one room's occupancy, or when the room needs more than one trigger.

---

### Example 14: TV hold (Template helper as a keep-on entity)

A living room's light with one PIR and no presence sensor turns off while everyone sits still through a film. A keep-on entity holds auto-off while it is `on`, and a media player never reads `on` (its states are `playing`, `paused`, `idle`, `off`), so the picker leaves it out. A Home Assistant Template helper turns "the TV is playing" into a binary sensor that does read `on`, and the rule stays visible: you decide whether `paused` counts.

**1. Template helper**, not a MoLight entry: go to **Settings → Devices & Services → Helpers → Create helper → Template → Template a binary sensor** and enter:

```text
Name:            TV Playing                    # → binary_sensor.tv_playing
State template:  {{ is_state('media_player.living_room_tv', 'playing') }}
```

To hold through pauses as well, use `{{ states('media_player.living_room_tv') in ['playing', 'paused'] }}`. A TV that is off or unavailable makes the template `off`, which is "not holding", never a hold.

**2. Virtual Light**

```text
Name:              Living Room                     # → light.living_room
Lights to control: light.living_room_real
Turn-off timeout:  300
Occupancy sensor:  binary_sensor.living_occupancy  # a Virtual Occupancy Sensor over the PIR, as in Example 2
Keep-on entities:  binary_sensor.tv_playing
```

While the TV plays, the timer and every other automatic turn-off are suspended; a manual off still works. When the TV stops, the hold releases: if the PIR still sees someone the light stays on as usual, and otherwise a fresh timer starts, so the lights go out five minutes after the film ends if nobody moves.

The same shape covers a numeric reading: a **Threshold** helper over `sensor.bathroom_humidity` with an upper limit and a hysteresis gives a binary sensor that is `on` while the shower is running, and it goes in the same field.

---

### Example 15: Porch light and the back door lock (turn-on and turn-off triggers)

Unlock the back door at night → porch light on; lock it → off. Motion on the porch still lights it while the door is locked. A lock is not a door sensor, but Home Assistant can trigger on it, and a light takes those triggers directly. The night schedule and the porch's occupancy sensor are set up like Example 6's.

**Virtual Light**

```text
Name:              Back Yard Porch               # → light.back_yard_porch
Lights to control: light.back_yard_porch_real
Turn-off timeout:  300
Occupancy sensor:  binary_sensor.porch_occupancy
Schedule sensor:   binary_sensor.night_window
Schedule mode:     Gate and keep state           # motion and the lock light it at night only
Turn-on triggers:  State, lock.back_door, To: Unlocked
Turn-off triggers: State, lock.back_door, To: Locked
```

Each trigger field is Home Assistant's own trigger editor, as in an automation: choose **Add trigger**, pick the state trigger, then the entity and its **To** state.

- Unlocking at night turns the light on exactly as motion would, at the auto-on brightness and color if set, and the 5-minute timer runs. During the day the schedule gate blocks it, as it blocks motion.
- Locking turns the light off straight away, as a manual off does: whatever was holding it, and the visit still in progress on the porch does not turn it back on. The next visit does. Locking while the light is off does nothing.
- A trigger acts when it fires and holds nothing: the door staying unlocked does not keep the light on past its timer.
- **Bedtime off:** a turn-off trigger on an entity that turns `on` when everyone is in bed, in each downstairs light, turns them all off, held or not. A decorative light in **Follow** mode with no sensors of its own stays off until its next schedule window, so nobody walking down at 2am brings it back.

---

### Example 16: Holiday decorations on the driveway light (Virtual Light Preset)

Most of the year the driveway light comes on when someone is there and turns off 5 minutes after they leave. Over the holidays its outlet powers the decorations, which should be on from 17:00 to 23:00, whoever is there. A settings preset holds the settings for that, so switching over and back is one pick each way.

**1. Virtual Schedule Sensor**

```text
Name:          Decorations Schedule            # → binary_sensor.decorations_schedule
Window start:
  Time:        17:00
Window end:
  Time:        23:00
```

**2. Virtual Light**, with its settings for the rest of the year

```text
Name:              Driveway                    # → light.driveway
Lights to control: light.driveway_real
Turn-off timeout:  300
Occupancy sensor:  binary_sensor.driveway_occupancy  # a Virtual Occupancy Sensor, as in Example 2
```

**3. Virtual Light Preset**: leave **Kind of light** at Virtual Light and the next page, **Start from a light**, blank

```text
Name:              Decorative                  # the option to pick on the light
Schedule sensor:   binary_sensor.decorations_schedule
Schedule mode:     Follow                      # on at 17:00, off at 23:00
```

The preset has no occupancy sensor, so nobody walking past at 2am lights the decorations.

**4. Offer the preset on the light**: open the **Configure** form of the Driveway entry and choose **Decorative** under **Settings presets**. The light now has `select.driveway_settings_preset`, with the options **Own settings** and **Decorative**. Pick one by hand, or let an automation do it.

**5. An automation**, not a MoLight entry:

```yaml
triggers:
  - trigger: time
    at: "12:00:00"
conditions:
  - condition: template
    value_template: "{{ (now().month, now().day) in [(12, 1), (1, 6)] }}"
actions:
  - action: select.select_option
    target:
      entity_id: select.driveway_settings_preset
    data:
      option: "{{ 'Decorative' if now().month == 12 else 'own_settings' }}"
```

- It switches on December 1 and back on January 6. If Home Assistant is down at noon on one of those days, pick the option by hand.
- The light's own settings are never changed, so there is nothing to set up again in January.
- Other lights can offer the same preset. Each keeps its own brightness, color and WLED preset, since this one leaves them blank.
- The option is the preset's name: after renaming the preset, change the automation too.

---

**Global "don't touch my lights" toggle:** make an `input_boolean.guest_mode` and drop it into the **Keep-on entities** field of any virtual light. While it's on, every automatic turn-off is suspended (timers, forced-offs, schedule window ends), but turn-ons and manual off still work. Every light also gets its own companion `... Auto-off` switch for the same thing per-room.
