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
