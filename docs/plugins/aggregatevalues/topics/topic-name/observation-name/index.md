---
title: observation-name
parent: topic-name
ancestor: MQTTAggregateValues
nav_order: 1
---

## [[[[observation-name]]]] sections

The name of the aggregated observation in the MQTT payload.
This can be any name.
For example: rainSumDay, outTempMinHour, etc.

### enable

Whether the aggregated value is published or not.
Valid values are `true` or `false`.
The default value is `true`.

### observation

The WeeWX observation to aggregate, rain, outTemp, etc,

### aggregation

The type of aggregation to perform.
See, [https://www.weewx.com/docs/customizing.htm#aggregation_types](https://www.weewx.com/docs/customizing.htm#aggregation_types)

### period

The time period over which the aggregation should occur.
Valid values are `hour`, `day`, `week`, `month`, `year`, `yesterday`, `last24hours`, `last7days`, `last31days`, or `last366days`.

### calculation_interval

How often, in minutes, to recalculate the aggregate.
The default depends on the `period`:

| `period` | Default |
| --- | --- |
| `hour`, `day` | 5 |
| `yesterday` | 1440 |
| `week`, `month`, `year`, `last24hours`, `last7days`, `last31days`, `last366days` | 60 |

The `hour` and `day` defaults assume a 5 minute archive interval.
