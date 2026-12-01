---
title: Invocation
parent: Configurator Mode
nav_order: 2
---

## Invocation

```
python3 $USER_ROOT/mqttpublish.py configure --help
python3 $USER_ROOT/mqttpublish.py simulate --help
```

The `configure` mode takes the WeeWX configuration file through `--config` and reports on it,
or generates one from the registered configuration spec.
The `simulate` mode sends test loop packets through a standalone MQTTPublish instance.
