<!-- markdownlint-disable first-line-heading  -->

## Description

A Weewx service publishes data to multiple MQTT topics.

Currently MQTT payloads of json, keyword (field1=value, field2=value..), and individual (each topic contains a single observation) are supported.

## Prerequisites

|Prerequisite                                                   |Version                  |
|---------------------------------------------------------------|-------------------------|
|[WeeWX](https://www.weewx.com)                                 |5.0.0 or higher          |
|[Python](https://www.python.org)                               |3.9.13 or higher         |
|[Paho MQTT Python client](https://pypi.org/project/paho-mqtt/) |1.6.1 or higher          |
|[MQTT](https://mqtt.org)                                       |3.1, 3.1.1, 5 or higher. |

*Note:* Early versions of Python 3 may work, but have not been explicitly tested.

*Note:* Not all 'supported' versions of the Paho MQTT client have been tested.

*Note:* Not all 'supported' versions of MQTT have been tested.

## Installing

This extension is installed using the [weectl extension utility](https://www.weewx.com/docs/5.0/utilities/weectl-extension/).
The latest release can be installed with the invocation

```shell
weectl extension install https://github.com/weewx-mqtt/publish/archive/refs/tags/latest.zip
```

If a specific version is desired, the invocation would look like

```shell
weectl extension install https://github.com/weewx-mqtt/publish/archive/refs/tags/vX.Y.Z.zip
```

where X.Y.Z is the release.
The list of releases can be found at [https://github.com/weewx-mqtt/publish/releases](https://github.com/weewx-mqtt/publish/releases).

The version under development can be installed from the master branch using the following invocation

```shell
weectl extension install https://github.com/weewx-mqtt/publish/archive/master.zip
```

Where `master` is the branch name.

*Note:* WeeWX 'package' installs add the user that performed the install to the `weewx` group.
This means that this user should not need to use `sudo` to install the `MQTTPublish` extension.
**But** in order to for this update to the `weewx` group to take affect, the user has to have logged out/in at least once or use one of the other methods that can be found on the web

*Note:* WeeWX pip installs that install WeeWX into a `Python virtual environment`, must 'activate' the environment performing the install. A typical invocation would look like this.

```shell
source ~/weewx-venv/bin/activate
```

## Configuring

MQTTPublish is installed with it disabled. Setting flag, [enable = true](https://weewx-mqtt.github.io/publish/common-options/#enable) and restarting WeeWX will start publishing MQTT data to the configured broker and topics.

The installation process will create a [MQTTPublish] section in the weewx configuration file.
It should be straightforward to modify this 'template'.
The [host](https://weewx-mqtt.github.io/publish/common-options/#host) and [topic(s)](https://weewx-mqtt.github.io/publish/common-options/#topic-name-sections) to publish to usually need to be configured.

Additional information on configuration MQTTPublish can be found in [help documentation](https://weewx-mqtt.github.io/publish/common-options).

**Note**, if you have a [StdRESTful][[MQTT]] section, you have probably installed this [MQTT publishing extension](https://github.com/matthewwall/weewx-mqtt).

## Configure MQTTPublish

The `mqttpublish` command can run in configure mode, providing functions to make it easier to
configure MQTTPublish, and validate the configuration without having to update a running WeeWX
instance.

```shell
python3 $USER_ROOT/mqttpublish.py configure --create-example mqttpublish.template.conf
python3 $USER_ROOT/mqttpublish.py configure --validate --config mqttpublish.template.conf
```

Additional information on running MQTTPublish in configuration mode can be found at this
[page](https://weewx-mqtt.github.io/publish/configurator-mode/).

## Updating

---
**Getting Help**

For additional information see the [help](https://weewx-mqtt.github.io/publish/home/).

Feel free to
[open an issue](https://github.com/weewx-mqtt/publish/issues/new),
[start a discussion in github](https://github.com/weewx-mqtt/publish/discussions/new),
[post on WeeWX google group](https://groups.google.com/g/weewx-user).
When doing so, see
[Help! Posting to weewx user](https://github.com/weewx/weewx/wiki/Help!-Posting-to-weewx-user) for information on capturing the log.
