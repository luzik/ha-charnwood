"""Constants for the Charnwood integration."""

from datetime import timedelta

DOMAIN = "charnwood"
CONF_PAIR = "pair"
UPDATE_INTERVAL = timedelta(seconds=10)

# The advertised service may differ from the service holding the temperature.
SERVICE_UUIDS = {
    "116eff00-d316-476f-b90e-e8b186ac4bc5",
    "2a51ff00-8045-425a-99bb-60ac5015c409",
}
STOVE_TEMPERATURE_UUID = "85c7ff00-c814-4363-9cfa-b4469459dc22"
