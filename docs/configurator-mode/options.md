---
title: Options
parent: Configurator Mode
nav_order: 3
---

## Options

The MQTTPublish `configure` mode uses `--config` to name the WeeWX configuration file.
Actions that read the configuration stanza require `--config`; `--create-example` and
`--print-configspec` generate from the registered spec without reading the file.

### --add-from ADD_FROM

Add the configuration in ADD_FROM to (but not update existing settings of) the stanza in `--config`.

### --config CONF

The WeeWX configuration file. Typically weewx.conf.

### --create-example CREATE_EXAMPLE

Create an example MQTTPublish configuration in CREATE_EXAMPLE, generated from the registered spec.

### --enable ENABLE

Enable or disable the MQTTPublish service in the `[MQTTPublish]` section of `--config`.

### --export EXPORT

Export the `[MQTTPublish]` stanza from `--config` to EXPORT.

### --no-backup

When updating the configuration specified with `--config`, do not back it up.

### --output OUTPUT

Instead of updating the WeeWX configuration (`--config`), write it to OUTPUT.

### --print-configspec PRINT_CONFIGSPEC

Write the registered configspec to PRINT_CONFIGSPEC.

### --remove

Remove the configuration stanza from the configuration specified with `--config`.

### --replace-with REPLACE_WITH

Replace the configuration stanza in `--config` with the one in REPLACE_WITH.

### --top-level

Use the complete input configuration as the MQTTPublish stanza.

### --update-from UPDATE_FROM

Update (and add to) the configuration stanza in `--config` with the one in UPDATE_FROM.

### --validate

Validate the configuration stanza in the configuration specified with `--config`.

The validation covers the `[MQTTPublish]` options, deprecated options, the placeholder topic
section, and the plugins named by the `[MQTTPublish]` `plugins` option. A missing plugin section, a
missing or unresolvable plugin path, and the deprecated `[[plugins]]` mapping are reported; the
validator of a plugin that provides one runs as well. The command exits 0 when there are no
messages and 1 when there are.

## The simulate command

### --max-loops MAX_LOOPS

The maximum number of 'wait loops' for the thread processing to terminate. The default is 5.

### --messages

The file with the test messages.

### The configuration file

The WeeWX configuration file used by the standalone publisher. It is required.
