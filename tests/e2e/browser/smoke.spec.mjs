import { expect, test } from "@playwright/test";

const USERNAME = "molight-e2e";
const PASSWORD = "molight-e2e-only";
const LIGHT_NAME = "Browser Scheduled";
const EDITED_LIGHT_NAME = "Browser Scheduled Edited";
const LIGHT_ENTITY_ID = "light.browser_scheduled";

test.describe.configure({ mode: "serial" });

async function login(page) {
  await page.goto("/");
  const username = page.getByRole("textbox", { name: "Username" });
  await expect(username).toBeVisible();
  await username.fill(USERNAME);
  await page.getByRole("textbox", { name: "Password" }).fill(PASSWORD);
  await page.getByRole("button", { name: /log in/i }).click();

  await expect(page.locator("home-assistant")).toBeVisible();
}

// Dialogs on some frontend versions keep hidden duplicates of their text; pick the last visible one.
function visibleText(page, text) {
  return page.getByText(text, { exact: true }).filter({ visible: true }).last();
}

// A closed dialog goes back one history entry after its animation, which would
// abort a page load started before then.
async function dialogClosed(page) {
  await page.waitForFunction(() => !history.state?.dialog);
}

async function closeDialog(page) {
  await page.getByRole("button", { name: "Close", exact: true }).filter({ visible: true }).last().click();
  await dialogClosed(page);
}

async function finishDialog(page) {
  await page.getByRole("button", { name: /finish/i }).click();
  await dialogClosed(page);
}

async function openAddFlow(page) {
  // Loading /add?domain= directly makes the integrations page handle the
  // route twice (firstUpdated and updated) and stack two confirmation
  // dialogs, which the dialog manager then closes on its own on slower or
  // older frontends. Navigate in-app instead, as the frontend's navigate() does.
  await page.goto("/config/integrations/dashboard");
  await expect(page.getByRole("button", { name: "Add integration" })).toBeVisible();
  await page.evaluate(() => {
    history.pushState(null, "", "/config/integrations/dashboard/add?domain=molight");
    window.dispatchEvent(
      new CustomEvent("location-changed", {
        detail: { replace: false },
        bubbles: true,
        composed: true,
      }),
    );
  });
  await expect(visibleText(page, "Do you want to set up MoLight?")).toBeVisible();
  await page.getByRole("button", { name: "OK", exact: true }).click();
  await expect(visibleText(page, "Add virtual entities")).toBeVisible();
}

async function expectFlowTitle(page, title) {
  await expect(visibleText(page, title)).toBeVisible();
}

async function clickFlowChoice(page, name) {
  await page.getByText(name, { exact: true }).click();
}

async function selectHaOption(page, label, option) {
  const field = page.getByLabel(label, { exact: true });
  await field.click();
  // Older frontends expose the menu entries as nameless options whose text
  // also appears in the closed select, so prefer the option role when present.
  // The whole text, since "Virtual Light" also starts "Virtual Light Preset".
  const entries = page
    .getByRole("option")
    .filter({ hasText: new RegExp(`^\\s*${option}\\s*$`) })
    .filter({ visible: true });
  await expect(entries.or(visibleText(page, option)).first()).toBeVisible();
  if ((await entries.count()) > 0) {
    await entries.last().click();
  } else {
    await visibleText(page, option).click();
  }
}

// The entity picker's rows are list items before Home Assistant 2026.11 and
// buttons from it.
function pickerRows(picker) {
  return picker
    .getByRole("listitem")
    .or(picker.getByRole("button", { name: /Select an entity/ }));
}

async function selectHaEntity(page, fieldIndex, entityName) {
  await pickerRows(page.locator("ha-selector-entity").nth(fieldIndex)).first().click();
  await visibleText(page, entityName).click();
}

async function submit(page) {
  await page.getByRole("button", { name: /submit|next/i }).click();
}

function timeoutField(page) {
  return page.getByRole("spinbutton", { name: /^Turn-off timeout/ });
}

async function fillTimeout(page, seconds) {
  await timeoutField(page).fill(String(seconds));
}

// The options flow prefills each settings set from the entry settings.
async function expectTimeout(page, seconds) {
  await expect(timeoutField(page)).toHaveValue(String(seconds));
}

async function createScheduledLight(page) {
  await openAddFlow(page);
  await clickFlowChoice(page, "Create a single entity");
  await selectHaOption(page, "Entity type", "Virtual Scheduled Light");
  await submit(page);

  await expectFlowTitle(page, "Virtual Scheduled Light");
  await page.getByRole("textbox", { name: /^Name/ }).fill(LIGHT_NAME);
  await selectHaEntity(page, 0, "E2E Main Light");
  await selectHaEntity(page, 1, "E2E Schedule");
  await submit(page);

  await expectFlowTitle(page, "Outside-schedule settings");
  await fillTimeout(page, 31);
  await submit(page);

  await expectFlowTitle(page, "Inside-schedule settings");
  await fillTimeout(page, 62);
  await submit(page);

  await finishCreatedDevice(page, LIGHT_NAME);
}

async function entryCard(page, name) {
  await page.goto("/config/integrations/integration/molight");
  const card = page.locator("ha-config-entry-row").filter({ hasText: name });
  // The 2026.1 frontend sometimes loads this page with an empty entry list
  // right after an options flow; reload once if it settles on "No entries".
  const empty = visibleText(page, "No entries");
  await expect(card.or(empty).first()).toBeVisible();
  if (await empty.isVisible()) {
    await page.reload();
  }
  await expect(card).toBeVisible();
  return card;
}

async function editScheduledLight(page) {
  const card = await entryCard(page, LIGHT_NAME);
  await card.getByRole("button", { name: /configure/i }).click();

  await expectFlowTitle(page, "Virtual Scheduled Light");
  await page.getByRole("textbox", { name: /^Name/ }).fill(EDITED_LIGHT_NAME);
  await submit(page);
  await expectFlowTitle(page, "Outside-schedule settings");
  await expectTimeout(page, 31);
  await fillTimeout(page, 32);
  await submit(page);
  await expectFlowTitle(page, "Inside-schedule settings");
  await expectTimeout(page, 62);
  await fillTimeout(page, 63);
  await submit(page);
  await expect(page.getByText(/options successfully saved/i)).toBeVisible();
  await finishDialog(page);
  await expect((await entryCard(page, EDITED_LIGHT_NAME))).toBeVisible();
}

async function expectStoredTimeouts(page, name, outside, inside) {
  const card = await entryCard(page, name);
  await card.getByRole("button", { name: /configure/i }).click();
  await expectFlowTitle(page, "Virtual Scheduled Light");
  await submit(page);
  await expectFlowTitle(page, "Outside-schedule settings");
  await expectTimeout(page, outside);
  await submit(page);
  await expectFlowTitle(page, "Inside-schedule settings");
  await expectTimeout(page, inside);
  // Close without saving.
  await closeDialog(page);
  await expect(visibleText(page, "Inside-schedule settings")).toBeHidden();
}

async function convert(page, menuChoice, entityLabel) {
  await openAddFlow(page);
  await clickFlowChoice(page, "Convert virtual lights");
  await clickFlowChoice(page, menuChoice);
  const light = page.getByRole("checkbox", {
    name: new RegExp(entityLabel, "i"),
  });
  await expect(light).toBeVisible();
  await light.check();
  await submit(page);
  const confirmationLabel = "I understand and want to convert these lights";
  const confirmation = page.getByRole("checkbox", {
    name: confirmationLabel,
    exact: true,
  });
  await visibleText(page, confirmationLabel).click();
  await expect(confirmation).toBeChecked();
  await submit(page);
  await expect(page.getByText(/converted 1 virtual light/i)).toBeVisible();
  await closeDialog(page);
}

async function entityState(page, entityId) {
  return page.evaluate(async (id) => {
    const tokens = JSON.parse(localStorage.getItem("hassTokens"));
    const response = await fetch(`/api/states/${id}`, {
      headers: { Authorization: `Bearer ${tokens.access_token}` },
    });
    if (!response.ok) {
      throw new Error(`Entity request failed: ${response.status}`);
    }
    return response.json();
  }, entityId);
}

test("create, edit, and round-trip-convert a Virtual Scheduled Light", async ({ page }) => {
  await login(page);
  await createScheduledLight(page);
  await editScheduledLight(page);

  await convert(
    page,
    "Convert Virtual Scheduled Lights to regular Virtual Lights",
    EDITED_LIGHT_NAME,
  );
  await convert(
    page,
    "Convert regular Virtual Lights to Virtual Scheduled Lights",
    EDITED_LIGHT_NAME,
  );

  // The browser fixture holds the schedule off.
  await expect
    .poll(async () => (await entityState(page, LIGHT_ENTITY_ID)).attributes.active_settings)
    .toBe("outside_schedule");
  const state = await entityState(page, LIGHT_ENTITY_ID);
  expect(state.entity_id).toBe(LIGHT_ENTITY_ID);
  expect(state.attributes.friendly_name).toBe(EDITED_LIGHT_NAME);
  // Converting to a schedule-gated light keeps the inside settings, and converting back
  // copies it into both.
  await expectStoredTimeouts(page, EDITED_LIGHT_NAME, 63, 63);
});

async function sectionPanel(page, title) {
  const panel = page.locator("ha-expansion-panel").filter({ hasText: title }).first();
  await expect(panel).toBeVisible();
  if ((await panel.getAttribute("expanded")) === null) {
    const collapsed = (await panel.boundingBox()).height;
    await panel.getByText(title, { exact: true }).first().click();
    await expect(panel).toHaveAttribute("expanded", "");
    // Let the expand animation finish so the pickers inside stay put: the
    // panel has grown and kept its height across two samples.
    let previous;
    await expect
      .poll(
        async () => {
          const { height } = await panel.boundingBox();
          const settled = height > collapsed && height === previous;
          previous = height;
          return settled;
        },
        { intervals: [100] },
      )
      .toBe(true);
  }
  return panel;
}

async function pickEntity(page, scope, label, entityName, { dispatch = false } = {}) {
  const picker = scope.locator("ha-selector-entity").filter({ hasText: label }).first();
  await expect(picker).toBeVisible();
  await picker.scrollIntoViewIfNeeded();
  // Multi-entity pickers list chosen entities first and an empty row last.
  await pickerRows(picker).last().click();
  const row = visibleText(page, entityName);
  // A row far down the list can sit below the viewport, where a click never lands.
  await (dispatch ? row.dispatchEvent("click") : row.click());
}

async function finishCreated(page, name) {
  await expect(page.getByText(new RegExp(`created configuration for ${name}`, "i"))).toBeVisible();
  await finishDialog(page);
}

// Every entry but a preset has a device, whose name and area the last page offers.
async function finishCreatedDevice(page, name) {
  await expect(page.getByRole("textbox", { name: "Device name" })).toHaveAttribute("placeholder", name);
  await finishDialog(page);
}

async function closeAbort(page, pattern) {
  await expect(page.getByText(pattern)).toBeVisible();
  await closeDialog(page);
}

async function startCreate(page, entityType) {
  await openAddFlow(page);
  await clickFlowChoice(page, "Create a single entity");
  await selectHaOption(page, "Entity type", entityType);
  await submit(page);
}

test("create an occupancy sensor, then hit the Entity ID already exists step", async ({ page }) => {
  await login(page);
  await startCreate(page, "Virtual Occupancy Sensor");
  await expectFlowTitle(page, "Virtual Occupancy Sensor");
  await page.getByRole("textbox", { name: /^Name/ }).fill("Browser Occupancy");
  await pickEntity(page, page, "Source sensor", "E2E Motion");
  await submit(page);
  await finishCreatedDevice(page, "Browser Occupancy");
  const state = await entityState(page, "binary_sensor.browser_occupancy");
  expect(state.attributes.friendly_name).toBe("Browser Occupancy");

  // The same name with a blank entity ID: the flow warns and offers to proceed.
  await startCreate(page, "Virtual Occupancy Sensor");
  await page.getByRole("textbox", { name: /^Name/ }).fill("Browser Occupancy");
  await pickEntity(page, page, "Source sensor", "E2E Raw Occupancy");
  await submit(page);
  await expectFlowTitle(page, "Entity ID already exists");
  await clickFlowChoice(page, "Create it anyway");
  await finishCreatedDevice(page, "Browser Occupancy");
  const second = await entityState(page, "binary_sensor.browser_occupancy_2");
  expect(second.attributes.friendly_name).toBe("Browser Occupancy");
});

test("discover sensors and lights in bulk", async ({ page }) => {
  await login(page);
  // Occupancy candidates: removal motion only (the others are wrapped above,
  // the disabled one is hidden).
  await openAddFlow(page);
  await clickFlowChoice(page, "Discover occupancy sensors");
  await expectFlowTitle(page, "Discover occupancy sensors");
  await submit(page);
  const removalMotion = page.getByRole("checkbox", { name: /E2E Removal Motion/ });
  await expect(removalMotion).toBeVisible();
  await expect(removalMotion).toBeChecked();
  await submit(page);
  await expectFlowTitle(page, "Occupancy sensor defaults");
  await submit(page);
  await closeAbort(page, /Created 1 virtual entit/);

  // Lights: every unwrapped light is offered; the Virtual Scheduled Light's member is not.
  await openAddFlow(page);
  await clickFlowChoice(page, "Discover lights");
  await expectFlowTitle(page, "Discover lights");
  await submit(page);
  const timerTarget = page.getByRole("checkbox", { name: /E2E Timer Target/ });
  await expect(timerTarget).toBeVisible();
  await expect(timerTarget).toBeChecked();
  await expect(page.getByRole("checkbox", { name: /E2E Main Light/ })).toHaveCount(0);
  await submit(page);
  await expectFlowTitle(page, "Light defaults");
  await submit(page);
  await closeAbort(page, /Created 5 virtual entit/);
  const wrapped = await entityState(page, "light.e2e_timer_target_2");
  expect(wrapped.attributes.friendly_name).toBe("E2E Timer Target");
});

test("assign an occupancy sensor to several lights", async ({ page }) => {
  await login(page);
  await openAddFlow(page);
  await clickFlowChoice(page, "Assign a sensor to several lights");
  await clickFlowChoice(page, "Assign an occupancy sensor");
  await expectFlowTitle(page, "Assign an occupancy sensor");
  await pickEntity(page, page, "Occupancy sensor", "Browser Occupancy");
  await submit(page);
  await expectFlowTitle(page, "Choose the lights");
  await pickEntity(page, page, "Lights", "E2E Timer Target");
  await submit(page);
  await closeAbort(page, /Assigned the sensor to 1 light\(s\) and removed it from 0/);
});

test("create a remote through its form", async ({ page }) => {
  await login(page);
  await startCreate(page, "Virtual Remote");
  await expectFlowTitle(page, "Virtual Remote");
  await page.getByRole("textbox", { name: /^Name/ }).fill("Browser Remote");
  await pickEntity(page, page, "Lights to control", EDITED_LIGHT_NAME);
  const turnOn = await sectionPanel(page, "Turn on");
  await pickEntity(page, turnOn, "Single-click buttons", "E2E Button");
  await submit(page);
  await finishCreatedDevice(page, "Browser Remote");
  const sensor = await entityState(page, "sensor.browser_remote_last_action");
  expect(sensor.state).toBe("unknown");
});

test("a light with a turn-on selection gets the selection step", async ({ page }) => {
  await login(page);
  await startCreate(page, "Virtual Light");
  await expectFlowTitle(page, "Virtual Light");
  await page.getByRole("textbox", { name: /^Name/ }).fill("Browser Selected");
  await pickEntity(page, page, "Lights to control", "E2E Color Temperature Light");
  const behavior = await sectionPanel(page, "Turn-on & turn-off behavior");
  await pickEntity(page, behavior, "Turn-on selection entities", "E2E Turn-on Selection");
  await submit(page);
  await expectFlowTitle(page, "Turn-on selection");
  await selectHaOption(page, "Fixed/fallback option", "Cozy");
  await submit(page);
  // Discovery above wrapped E2E Color Temperature Light, so the pick is that virtual light.
  await expectFlowTitle(page, "Wrapped virtual lights");
  await expect(page.getByText(/are virtual lights: E2E Color Temperature Light\./)).toBeVisible();
  await submit(page);
  await finishCreatedDevice(page, "Browser Selected");
  const state = await entityState(page, "light.browser_selected");
  expect(state.attributes.friendly_name).toBe("Browser Selected");
});

// Opens the Virtual Scheduled Light's inside-schedule form and its Standby section.
async function openStandby(page, name) {
  const card = await entryCard(page, name);
  await card.getByRole("button", { name: /configure/i }).click();
  await expectFlowTitle(page, "Virtual Scheduled Light");
  await submit(page);
  await expectFlowTitle(page, "Outside-schedule settings");
  await submit(page);
  await expectFlowTitle(page, "Inside-schedule settings");
  return sectionPanel(page, "Standby");
}

function standbyBrightness(page) {
  return page.getByRole("spinbutton", { name: /^Standby brightness/ });
}

function standbyColor(standby) {
  return standby.locator("ha-selector-color_rgb input");
}

async function saveOptions(page) {
  await submit(page);
  await expect(page.getByText(/options successfully saved/i)).toBeVisible();
  await finishDialog(page);
}

test("set and clear a standby brightness and color", async ({ page }) => {
  await login(page);
  let standby = await openStandby(page, EDITED_LIGHT_NAME);
  await selectHaOption(page, "Standby color mode", "Color");
  await standbyColor(standby).fill("#ff8000");
  await submit(page);
  // The section's rule is reported for the form, and the form keeps the color.
  await expect(page.getByText(/standby color needs a standby brightness/i)).toBeVisible();
  standby = await sectionPanel(page, "Standby");
  await expect(standbyColor(standby)).toHaveValue("#ff8000");
  await standbyBrightness(page).fill("5");
  await saveOptions(page);

  standby = await openStandby(page, EDITED_LIGHT_NAME);
  await expect(standbyBrightness(page)).toHaveValue("5");
  await expect(standbyColor(standby)).toHaveValue("#ff8000");
  // Clearing takes a blank brightness and the Standby color mode field set to None.
  await selectHaOption(page, "Standby color mode", "None");
  await standbyBrightness(page).fill("");
  await saveOptions(page);

  standby = await openStandby(page, EDITED_LIGHT_NAME);
  await expect(standbyBrightness(page)).toHaveValue("");
  await expect(standbyColor(standby)).not.toHaveValue("#ff8000");
  await closeDialog(page);
  await expect(visibleText(page, "Inside-schedule settings")).toBeHidden();
});

async function callService(page, domain, service, data) {
  const status = await page.evaluate(
    async ([path, body]) => {
      const tokens = JSON.parse(localStorage.getItem("hassTokens"));
      const response = await fetch(path, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${tokens.access_token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
      });
      return response.status;
    },
    [`/api/services/${domain}/${service}`, data],
  );
  expect(status).toBe(200);
}

// Home Assistant's own trigger editor, one per field: turn-on first, then turn-off.
function triggerEditor(page, index) {
  return page.locator("ha-selector-trigger").nth(index);
}

async function addStateTrigger(page, editor, entityName) {
  await editor.scrollIntoViewIfNeeded();
  await editor.getByRole("button", { name: "Add trigger" }).click();
  await expect(visibleText(page, "Add trigger")).toBeVisible();
  // The dialog opens with its search field focused; on the 2026.1 frontend
  // that field has no accessible name to find it by.
  await page.keyboard.type("state");
  // Named "State" on 2026.1 and "State changed" on 2026.12, with one description.
  // The 2026.1 results are rows that Playwright reads as inert and that move
  // while the search settles, so the click is dispatched on the row itself.
  await page
    .getByText(/the state of an entity \(or attribute\) changes/i)
    .filter({ visible: true })
    .last()
    .dispatchEvent("click");
  // The numeric state trigger has no To field.
  await expect(editor).toContainText("To (optional)");
  const entity = editor.locator("ha-selector-entity").first();
  await expect(entity).toBeVisible();
  await pickerRows(entity).last().click();
  await visibleText(page, entityName).click();
}

async function expectTurnedOffByDoor(page, entityId, doorState) {
  await callService(page, "light", "turn_on", { entity_id: entityId });
  await expect.poll(async () => (await entityState(page, entityId)).state).toBe("on");
  await callService(page, "molight_testbed", "set_state", {
    entity_id: "binary_sensor.e2e_door",
    state: doorState,
    attributes: {},
  });
  await expect.poll(async () => (await entityState(page, entityId)).state).toBe("off");
}

test("add a turn-off trigger by hand, and it fires", async ({ page }) => {
  await login(page);
  await startCreate(page, "Virtual Light");
  await expectFlowTitle(page, "Virtual Light");
  await page.getByRole("textbox", { name: /^Name/ }).fill("Browser Triggers");
  await pickEntity(page, page, "Lights to control", "E2E Timer Target", { dispatch: true });
  await expect(visibleText(page, "Turn-on triggers")).toBeVisible();
  await expect(visibleText(page, "Turn-off triggers")).toBeVisible();
  await addStateTrigger(page, triggerEditor(page, 1), "E2E Door");
  await submit(page);
  // Discovery above wrapped E2E Timer Target, so the pick is that virtual light.
  await expectFlowTitle(page, "Wrapped virtual lights");
  await submit(page);
  await finishCreatedDevice(page, "Browser Triggers");
  await expectTurnedOffByDoor(page, "light.browser_triggers", "on");

  // The options form shows the stored trigger, and saving it keeps it.
  const card = await entryCard(page, "Browser Triggers");
  await card.getByRole("button", { name: /configure/i }).click();
  await expectFlowTitle(page, "Virtual Light");
  await expect(triggerEditor(page, 1)).toContainText("E2E Door");
  await expect(triggerEditor(page, 0)).not.toContainText("E2E Door");
  await saveOptions(page);
  await expectTurnedOffByDoor(page, "light.browser_triggers", "off");
});

async function openConfigure(page, name, title) {
  const card = await entryCard(page, name);
  await card.getByRole("button", { name: /configure/i }).click();
  await expectFlowTitle(page, title);
}

test("make a settings preset from a light, offer it on the light and pick it", async ({ page }) => {
  await login(page);
  await startCreate(page, "Virtual Light Preset");
  await expect(page.getByText(/choose the kind of light/i)).toBeVisible();
  await submit(page);
  await expectFlowTitle(page, "Start from a light");
  // The page focuses its only field as it opens, which can undo a pick made that fast.
  await expect(async () => {
    await pickEntity(page, page, "Start from the settings of", "Browser Triggers");
    await expect(page.locator("ha-selector-entity")).toContainText("Browser Triggers", { timeout: 2_000 });
  }).toPass({ timeout: 60_000 });
  await submit(page);
  await expectFlowTitle(page, "Virtual Light Preset");
  // The light's settings are filled in, its name is not.
  await expectTimeout(page, 300);
  await expect(triggerEditor(page, 1)).toContainText("E2E Door");
  const name = page.getByRole("textbox", { name: /^Name/ });
  await expect(name).toHaveValue("");
  await name.fill("Browser Decorative");
  await fillTimeout(page, 77);
  await submit(page);
  await finishCreated(page, "Browser Decorative");

  await openConfigure(page, "Browser Triggers", "Virtual Light");
  await expect(page.getByText(/uses the settings preset/i)).toHaveCount(0);
  const offered = page.getByRole("checkbox", { name: "Browser Decorative" });
  await offered.scrollIntoViewIfNeeded();
  // Newer frontends draw the box over the input, which a click has to get past.
  await offered.click({ force: true });
  await expect(offered).toBeChecked();
  await saveOptions(page);

  const picker = "select.browser_triggers_settings_preset";
  await expect
    .poll(async () => (await entityState(page, picker)).attributes.options)
    .toEqual(["own_settings", "Browser Decorative"]);
  await callService(page, "select", "select_option", { entity_id: picker, option: "Browser Decorative" });
  expect((await entityState(page, picker)).state).toBe("Browser Decorative");
  const light = "light.browser_triggers";
  await callService(page, "light", "turn_on", { entity_id: light });
  const { finishes_at } = (await entityState(page, light)).attributes;
  // The light's own 300 s would leave far more.
  expect(new Date(finishes_at) - new Date()).toBeLessThan(90_000);

  // The light's form names the preset, and still shows the light's own timeout.
  await openConfigure(page, "Browser Triggers", "Virtual Light");
  await expect(visibleText(page, "Uses the settings preset Browser Decorative")).toBeVisible();
  await expect(page.getByText(/this form edits the light's own settings/i)).toBeVisible();
  await expectTimeout(page, 300);
  await expect(page.getByRole("checkbox", { name: "Browser Decorative" })).toBeChecked();
  await saveOptions(page);
  await expect.poll(async () => (await entityState(page, picker)).state).toBe("Browser Decorative");
});
