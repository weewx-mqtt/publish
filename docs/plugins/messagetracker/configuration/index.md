---
title: Configuration
parent: MQTTMessageTracker
ancestor: MQTTMessageTracker
nav_order: 1
---
{% include messagetracker_warning.html %}

## The `[MQTTMessageTracker]` section

### plugin

The plugin to be used.

### enable

Whether the plugin is enabled or not.
Valid values: `true` or `false`
Default is `true`.

### data_binding

The WeeWX data binding that identifies the separate database to write to.
The install adds a `message_tracker_binding`; see
[Enabling the plugin](../index.md#enabling-the-plugin).
Required; there is no default, so the tracker never writes to the weather database by accident.

### create_database

Whether to create the database if it does not exist.
Valid values: `true` or `false`
Default is `true`.

### table

The name of the table to create and write to.
It must start with a letter or an underscore and contain only letters, digits and underscores.
Default is `mqtt_message_tracker`.

### confirmed_retention

How long, in seconds, to keep a confirmed message in topics that do not set their own.
A message is confirmed when any of its attempts is `confirmed`.
Set to `0` to keep them forever.
Default is `604800` (7 days).

The clock starts at the attempt that confirmed the message. Pruning a confirmed message frees
space and loses history, but no message that a republish could recover.

### error_retention

How long, in seconds, to keep an unresolved message in topics that do not set their own.
A message is unresolved while its latest attempt is `failed` or `unconfirmed`.
Set to `0` to keep them forever.
Default is `0`.

The clock starts at the latest attempt. An unresolved message is one a republish can still recover,
so pruning it removes that opportunity. The default keeps them until they are resolved, which lets
the table grow during an outage; set a finite value to bound it.

A message whose outcome is still `inflight` is not pruned by either option; the startup sweep and a
disconnect mark it `unconfirmed`, which `error_retention` then bounds.
See [Pruning](../prune/index.md) for how the retentions work.

### prune_interval

How often, in seconds, to check for messages to delete.
Default is `3600`.
Set to `0` to disable automatic pruning; the startup sweep still runs.

A prune deletes confirmed messages older than `confirmed_retention`, and unresolved messages older
than `error_retention`. Each message is deleted with its whole history. No pruning happens while
every retention is `0`. See [Pruning](../prune/index.md) for the policy.

### Advanced options

These control how the tracker buffers and writes publishes. The defaults are suitable for normal
use. See [Internals](../internals/index.md) for the implementation details.

#### queue_size

The maximum number of publishes to hold before they are dropped.
Default is `10000`.

#### batch_size

The maximum number of publishes written at a time.
Default is `100`.

#### pending_ttl

How long, in seconds, to keep a report that arrives before the publish it belongs to.
This can happen because the report can arrive before the tracker has written the publish.
Default is `60`.

#### shutdown_timeout

How long, in seconds, to wait for the tracker to finish writing and stop.
Default is `10`.

### topics

See [topics](topics/index.md) for the `[[topics]]` section and its per-topic options.

### republish

See [republish](republish/index.md) for the `[[republish]]` section.
