# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed

- The shipped `username` and `password` options are blank and treated as unset, so a default
  configuration connects anonymously instead of sending the literal string 'None' as credentials (#45).
- Log connection and disconnect failures with their MQTT v5 reason code description
  instead of paho's generic `Unknown error`.
- `multiprocess` works on macOS and Python 3.14, no longer locks or stalls on the data queue
  (#39), does not stall when WeeWX logs from inside the worker, and shutting down no longer
  hangs when the worker does not stop; a worker that exits is reported with its exit code
  instead of records being fed to it silently.
- Failed MQTT connections are now detected and logged as errors; the on_connect callback had
  been ignoring paho's return code.
- `log_mqtt = true` now enables paho's MQTT logging; the code had been reading a non-existent
  `mqtt_log` option instead.
- Refined duplicate suppression: now compares thresholds against unformatted values and safely handles `None` types.
- The `interval_end_ts` field is published only for topics with `minimum_interval`, when an interval
  has rolled over and there is data to publish; it is no longer published as null otherwise.
- TLS 1.2 works on builds that no longer provide the legacy 'PROTOCOL_TLSv1_2' constant (e.g.,
  one built against OpenSSL 4); an unavailable 'tls_version' is now reported as invalid instead
  of raising a KeyError.
- MQTTConfigHA now ensures published values use WeeWX units; the `mile` unit is reported as `mi` and
  the `no2` device class is `nitrogen_dioxide`.
- An MQTTConfigHA device is enabled by default when `enable` is omitted, as documented, instead of
  being skipped.
- The MQTTArchiveValues plugin no longer prints the archive record to stdout.
- A plugin section without a 'plugin' or 'module' option is logged as an error and skipped instead
  of raising a KeyError that stopped the publishing worker.

### Changed

- A configured username without a password is now sent to the broker, previously MQTTPublish and
  `mqtttracker republish` attempted an anonymous connection instead.
- Shutdown:
  - Threads and processes are stopped with timeouts, and shutdown log messages are consistent.
  - A QoS > 0 publish that paho queues while disconnected is now tracked as in flight, so shutdown
    waits for it to be sent after reconnecting.
  - The Logger owns the logging thread that drains the log queue: shutting down flushes queued
    messages, is safe to call more than once, and no longer stalls process exit if it was skipped.
- Logging:
  - Messages follow the shared weewx-mqtt wording and format, with consistent terminology across
    connection lifecycle, error, validation and deprecation messages, and log line prefixes of the
    form `(component-thread_id-archive_timestamp)`.
  - The startup environment is logged (version, WeeWX version, Python, platform, locale,
    paho.mqtt, logging settings, and record augmentation/generation), and configuration diagnostics
    use the shared 'Label: value.' format.
  - Topics are logged once instead of twice.
  - A publish while disconnected is no longer logged as an error: at QoS 0 paho drops the message,
    which is what at-most-once permits, and at QoS > 0 paho queues it for the network loop.
- MQTT reconnects are handled by the paho mqtt network loop, which keeps reconnecting until the
  broker is available again. The reconnect backoff is configured with `min_delay` and `max_delay`.
  The initial connection uses the same loop, so a broker that is down at startup is retried in
  place instead of consuming the publishing thread's restart budget.
- The standalone `mqttpublish.py` command now takes `configure` and `simulate` subcommands; the old
  `--messages` mode is `simulate`.

### Added

- Support username-only broker authentication in MQTTPublish and `mqtttracker republish` when the
  password is unset or empty. The username is hidden in the related configuration logs and output.
- Added configure mode to the `mqttpublish` command, using the shared `user.weewx_common`
  configurator (API 1.2): `--create-example`, `--print-configspec`, `--validate`, `--export`,
  `--add-from`, `--update-from`, `--replace-with`, `--remove`, `--output`, `--no-backup`,
  `--top-level`, and `--enable` for the `[MQTTPublish]` section, plus a `simulate` command for
  test loop packets.
  - It validates each plugin named by the `[MQTTPublish]` `plugins` option: a missing plugin
    section, a missing or unresolvable plugin path, and the deprecated `[[plugins]]` mapping are
    errors, and the validator of a plugin that provides one runs as well. Plugins without a
    validator are presence-only.
- Validate the MQTTPublish configuration at startup with the shared `user.weewx_common` validator
  (API 1.2). Unknown options and deprecated options are reported before anything is configured from
  them, and `[[topics]][[[topic-name]]]` and `[[[[fields]]]][[[[[field-name]]]]]` are checked
  against the option reference. `stop_on_validation_errors` controls whether the errors stop WeeWX
  from starting or are only logged (the default).
- Each of the shipped plugins now exposes a configuration validator, wired in via
  `MQTTPlugin.configuration`, for the shared configurator to run against each configured plugin
  section:
  - `MQTTArchiveValues` exposes a `MQTTArchiveValuesConfiguration` validator.
  - `MQTTAggregateValues` exposes a `MQTTAggregateValuesConfiguration` validator, covering
    `offset` and `[[topics]][[[topic-name]]][[[[observation-name]]]]`.
  - `MQTTMessageTracker` exposes a `MQTTMessageTrackerConfiguration` validator, covering its
    top-level options, `[[republish]]` and `[[topics]][[[topic-name]]]`.
  - `MQTTConfigHA` exposes a `MQTTConfigHAConfiguration` validator: the plugin-level options and
    `[[devices]][[[device-id]]]` are checked, a device's `[[[[device]]]]` and
    `[[[[origin]]]]` stay free-form, and `[[[[component_data]]]]` and `[[[[topics]]]]` are
    checked with the plugin's own hooks.
- The `MQTTArchiveValues` plugin now supports `ignore_fields` and `add_fields` in the topic section
  (`[[topics]][[[topic-name]]]`), so each topic can tune which archive fields it carries.
- Plugin framework:
  - A plugin can be loaded multiple times with different configurations.
  - Added `on_publish` and `on_disconnect` plugin callbacks, with the `monitor_on_publish` and
    `monitor_on_disconnect` options to monitor their execution time.
  - Added a `mqtt_publish` plugin callback: the immediate timing runs before the message is
    published, the delay timing runs after and provides the message id.
  - Plugins can optionally implement a `shutdown` method, called when the publishing thread stops.
  - The data queue size is passed into plugin callbacks.
- Added alpha support for the `MQTTMessageTracker` plugin, which records the outcome of each
  publish to the tracked topics (`failed`, `inflight`, `confirmed` or `unconfirmed`) in a database
  of its own. The install adds a disabled `[MQTTMessageTracker]` section, a
  `message_tracker_binding` and a `message_tracker` database. See
  https://weewx-mqtt.github.io/publish/plugins/messagetracker/
  - It can republish unresolved messages after the connection returns (`[[republish]]`:
    `on_startup`, `on_reconnect`, `include_before_last_success`), prune old messages with
    `confirmed_retention` (default 7 days) and `error_retention` (default 0), and reject tracked
    topics published at QoS 0.
- Added the `mqtttracker` tool with `republish`, `prune` and `status` subcommands. It finds WeeWX
  when run by path, so it runs without `PYTHONPATH`.
- Added a `wait_for_inflight` option, so shutdown can wait for paho to confirm in-flight messages.
- Added a `wait_for_thread_shutdown` option (default 10 seconds) to bound how long shutdown waits
  for threads.

### Deprecated

- `[PublishWeeWX]` was replaced by `[MQTTPublish]` (prior to V1) and is no longer supported; the
  compatibility service is removed and a `[[PublishWeeWX]]` subsection is reported as a validation
  error.
- `[MQTTPublish]` / `[[lwt]]` has changed to `[MQTTPublish]` / `[[availability_topic]]`. It is no
  longer converted and is reported as a validation error. See,
  https://weewx-mqtt.github.io/publish/common-options/availability-topic.html
- `[MQTTPublish]` `[[topics]]` / `[[[topic-name]]]` / `[[[[aggregates]]]]` has been replaced by the
  `MQTTAggregateValues` plugin. It is no longer converted and is reported as a validation error.
  See, https://weewx-mqtt.github.io/publish/plugins/aggregatevalues/
- `[MQTTPublish]` `max_retries`, `wait_between_retries`, and `wait_for_connection` are deprecated
  and no longer used. Reconnection is handled by the paho mqtt network loop, configured with
  `min_delay` and `max_delay`. See, https://weewx-mqtt.github.io/publish/common-options/
- `[MQTTConfigHA]` `component_data` is deprecated, configure it in each device's
  `[[[[component_data]]]]` section. It is still honoured as the default for every device.
- `[MQTTArchiveValues]` plugin-level `ignore_fields` and `add_fields` are deprecated, configure them
  in each topic's section. They are still honoured as the default for every topic.

## [1.3.0]

### Fixed

- MQTTConfigHA no longer 'advertises' an availability topic when MQTTPublish is not publishing to it.

### Enhancements

- Support additional data types when publishing 'individual' topics.
- Empty the data queue as part of shutting down. This speeds up shut down when the queue has grown.
- Limit the publishing of redundant/duplicate data (#27).
- Move plugin config to top level (#32).
- Ability to configure a default value for all components belonging to a device (#33).
- Renamed the [[lwt]] section of MQTTPublish to [[availability_topic]]
- Options to monitor queue processing, see https://weewx-mqtt.github.io/publish/common-options/#monitor_queue

  For help migrating from 1.2.0 and prior see, https://weewx-mqtt.github.io/publish/upgradeguides/from120/

Alpha release support for ArchiveValues plugin, see https://weewx-mqtt.github.io/publish/plugins/archivevalues/
Alpha release support for running the publishing code in a separate process, see https://weewx-mqtt.github.io/publish/common-options/#multiprocess

## [1.2.0]

### Enhancements

- Added `publish_fields` option.
- Added more 'examples' to the configuration section that is 'installed' into weewx.conf.

## [1.1.0]

### Fixes

- Correct handling of conversion_type and format_string options.
  Note: Now the default conversion_type is 'None', meaning no conversion is performed.
- Better handling of tls related default values.
- Support aggregate values
  Ability to configure the WeeWX database binding used to calculate aggregates. (#7)
  Support for specifying a WeeWX unit systemt to convert all observations to. (#8)
  When an observation has a unit specified, use that when appending to the observation name.
- Reconnect logic (#14)
- Allow shutdown when attempting to (re)connect (#14)
- Perform MQTT disconnect on shut down and send 'offline' message.

### Enhancements

- Use the week_start configuration option of the the `[station]` when calculating week aggregates.
- Improvements when running in 'standalone mode'.
- Ability to configure how long to wait between connection attemps (#14)
- Ability to configure the maximum attempts to start the publishing thread (#14)
- Ability to configure how long to wait for data to be in data processing queue.
- Added `ignore_fields` option.
- Beta support for plugins to provide additional functions.
  Beta version of aggregate values has been moved to a plugin.
  Beta version of publishing Home Assistant MQTT Device Discovery messages.
