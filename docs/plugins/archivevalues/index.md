---
title: MQTTArchiveValues
parent: Plugins
nav_order: 3
---
{% include archivevalues_warning.html %}

## The `[MQTTArchiveValues]` section

### plugin

The plugin to be used.

### enable

Whether the plugin is enabled or not.
Valid values: `true` or `false`
Default is `true`.

### Deprecated options

`ignore_fields` and `add_fields` were originally set in the `[MQTTArchiveValues]` section.
They are still honoured there as the default for every topic, but configure them in the
`[[topics]][[[topic-name]]]` section instead.
The plugin logs a deprecation notice when either is set at the plugin level.
