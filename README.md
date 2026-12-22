# Home Display for Home Assistant

This custom integration polls the local Home Display API and exposes the
active layout, mode, privacy state, trigger, remaining override time and
stream health. The display operates independently when Home Assistant is
offline.

Copy `custom_components/home_display` to Home Assistant or add this
repository as a custom HACS integration. Restart Home Assistant and add
**Home Display** under **Devices & services**. Enter the display's trusted
HTTPS origin and a dedicated revocable API token issued by the display.
A read token supports state reporting. Layout and other control actions
require a control token. Emergency requests require an emergency token.

Use the config entry selector when creating a `home_display.control` action.
Example:

```yaml
action: home_display.control
data:
  entry_id: DISPLAY_CONFIG_ENTRY_ID
  action: select
  layout: focus
  mode: event
  trigger: entry-door
  duration: 30
  priority: 20
```

Other actions are `pin`, `auto`, `diagnostics`, and `lock`. A Stream Deck
profile that calls Home Assistant can use a script wrapping the same action.
The integration does not expose an unlock action.

Run `python3 -m unittest discover -s tests -v` for the isolated client test.
The Home Assistant config flow and entity lifecycle require testing in a
Home Assistant test instance.

Newer Home Display instances advertise per-device actions, layouts, widget IDs
and module status through the capabilities sensor. The control service rejects
actions the selected instance does not advertise. The action field accepts
the advertised action string.

```yaml
action: home_display.control
data:
  entry_id: DISPLAY_CONFIG_ENTRY_ID
  action: countdown.start
  target: main-timer
  seconds: 300
```

Use `announcement.show` with `target`, `text` and optional `expires` in seconds.
Use `blank` and `restore` for the output. The screen continues running locally
when Home Assistant is offline.

## Publish Home Assistant entities

Select **Publish selected entity states** when setting up a display or from the
integration's options. Enable **Display control and status** independently. Use
an `entity_status` token from the display for publishing and select up to 100
entities. Home Assistant sends their raw state values every 15 seconds, without
attributes. Home Display accepts updates only for IDs assigned to its HA entity
status widgets, and shows `unavailable` after a minute without updates.

Match the widget's entity ID to the selected HA entity, for example
`cover.garage_door` or `lock.front_door`. No HA token is needed on Home Display.
Existing integration entries retain their original control behavior.

## Queue a sequence from Home Assistant

Use `home_display.run_sequence` with an entry that has **Display control and
status** enabled. The display handles the waits locally after it accepts the
sequence, so the HA action returns without waiting for the camera to hide.

```yaml
action: home_display.run_sequence
data:
  entry_id: DISPLAY_CONFIG_ENTRY_ID
  steps:
    - action: camera.show
      target: door-overlay
    - action: wait
      seconds: 10
    - action: camera.hide
      target: door-overlay
```

### Optional remote unlock

Enable remote unlock on Home Display and issue a dedicated `display_unlock`
token for Home Assistant. In the integration options, enable **Allow Home
Assistant to unlock this display** and enter that token in **Dedicated display
unlock token**. Display control must also be enabled. The **Unlock Home Display**
action (`home_display.unlock`) then accepts the configured display as its target.
If the display is asleep, wake it first with `display.enable`.

Unlock is disabled by default. Setup does not send an unlock request to test
the credential. To disable access, turn off the option and revoke its token on
Home Display.


For a Home Display **Current weather** or **Weather forecast** widget, select its `weather.*` entity under
**Entities to publish**. The integration sends current condition and
temperature when available. Older Home Display versions can still receive
the regular entity states. The publisher checks whether the display requests
a forecast once a minute, then refreshes each requested provider's daily
forecast every 15 minutes. The provider must support daily forecasts.
