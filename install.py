#    Copyright (c) 2025-2026 Rich Bell <bellrichm@gmail.com>
#
#    See the file LICENSE.txt for your full rights.
#

""" Installer for mqttpublish service.

To uninstall run
wee_extension --uninstall=mqttpublish
"""

from io import StringIO

import configobj

from weecfg.extension import ExtensionInstaller

VERSION = "2.0.0-rc05a"

MQTTPUBLISH_CONFIG = """

[MQTTPublish]
    # --------------------------------------------------------------------------------
    # Publish to MQTT on loop or archive creation.
    # For additional help on configuring see, https://weewx-mqtt.github.io/publish/common-options/
    # --------------------------------------------------------------------------------

    # Whether the service is enabled or not.
    # Valid values: true or false
    # Default is true.
    enable = false

    # Controls if validation errors raise an exception (stopping WeeWX from starting) or are only logged.
    # Default is false.
    stop_on_validation_errors = false

    # Controls the MQTT logging.
    # Default is false.
    log_mqtt = false

    # The minimum number of seconds to wait between reconnect attempts.
    # Default is 1.
    min_delay = 1

    # The maximum number of seconds to wait between reconnect attempts.
    # Default is 120.
    max_delay = 120

    # The number of seconds to wait for in-flight messages to be confirmed when shutting down.
    # Default is 2.
    wait_for_inflight = 2

    # The clientid to connect with.
    # Default is MQTTPublish-xxxx.
    #    Where xxxx is a random number between 1000 and 9999.
    clientid =

    # The MQTT server.
    # Default is localhost.
    host = localhost

    # Maximum period in seconds allowed between communications with the broker.
    # Default is 60.
    keepalive = 60

    # The port to connect to.
    # Default is 1883.
    port = 1883

    # The MQTT protocol to use
    # Valid values: MQTTv31, MQTTv311, MQTTv5
    # Default is MQTTv311,
    protocol = MQTTv311

    # The username for broker authentication.
    # Set both username and password, or neither, unless send_username_without_password is true.
    # Default is unset; leave both unset when the broker allows anonymous access.
    username =

    # The password for broker authentication.
    # Set both username and password, or neither, unless send_username_without_password is true.
    # Default is unset; leave both unset when the broker allows anonymous access.
    password =

    # Send the username without a password.
    # Requires a non-empty username and an unset or empty password.
    # For example, some brokers expect an API key in the username field.
    # Default is false.
    send_username_without_password = false

    # A list of plugins for MQTTPublish.
    # Each entry must have a corresponding section, [plugin-name] in the weewx configuration file.
    # The plugin option in the [plugin-name] section must have a value.
    plugins = MQTTAggregateValues, MQTTConfigHA, MQTTArchiveValues, MQTTMessageTracker

    # The TLS options that are passed to tls_set method of the MQTT client.
    # For additional information see, https://eclipse.org/paho/clients/python/docs/strptime-format-codes
    [[tls]]
        # Turn tls on and off.
        # Default is true.
        enable = false

        # Path to the Certificate Authority certificate files that are to be treated as trusted by this client.
        ca_certs =

        # The PEM encoded client certificate and private keys.
        # Default is None
        certfile = None

        # The certificate requirements that the client imposes on the broker.
        # Valid values: none, optional, required
        # Default is required,
        certs_required = required

        # The encryption ciphers that are allowable for this connection. Specify None to use the defaults
        # Default is None.
        ciphers = None

        # The private keys.
        # Default is None
        keyfile = None

        # The version of the SSL/TLS protocol to be used.
        # Valid values: sslv2, sslv23, sslv3, tls, tlsv1, tlsv11, tlsv12.
        # Default is tlsv12.
        tls_version = tlsv12

    [[availability_topic]]
        # The topic that the availability status will be published on.
        # Default is 'status'.
        topic = 'status'

        # The message sent when MQTTPublish comes online.
        # Default is 'online'.
        online_payload ='online'

        # The message sent when MQTTPublish goes offline.
        # Default is 'offline'.
        offline_payload = offline

    [[topics]]
        [[[REPLACE_ME]]]
            # Controls if the topic is published.
            # Default is true.
            publish = false

            # The binding, loop or archive.
            # Default is 'archive, loop'.
            binding = archive, loop

            # A comma separated list of fields that are not published.
            # This is a short hand notation for having to configure each field and setting ignore = True in its section.
            # ignore_fields =

            # A comma separated list of fields that are to be published.
            # This is a short hand notation for having to configure each field and setting ignore = False in its section.
            # publish_fields =

            # The unit system for data published to this topic.
            # The default is US.
            unit_system = US

            # --------------------------------------------------------------------------------
            # The following options can be set at the [MQTTPublish] level and overridden here.
            # This has the potential to greatly reduce the verbosity of the configuration.
            # --------------------------------------------------------------------------------

            # The QOS level to publish to.
            # Default is 0
            qos = 0

            # The MQTT retain flag.
            # The default is False.
            retain = False

            # The format of the MQTT payload.
            # Currently support: individual, json, keyword
            # The default is 'json'
            type = json

            [[[[fields]]]]
                [[[[[REPLACE_ME]]]]]
                    # The WeeWX name of the data to be published.
                    # Default is the config section name.
                    # name =

                    # The WeeWX unit to convert the data being published to.
                    # Default is None.
                    # unit =

                    # --------------------------------------------------------------------------------
                    # The following options can be set at the [[topic-name]] level and overridden here.
                    # This has the potential to greatly reduce the verbosity of the configuration.
                    # --------------------------------------------------------------------------------

                    # True if the field should not be published.
                    # Valid values: True, False.
                    # Default is  False
                    ignore = true

                    # The WeeWX name of the data to be published.
                    # Default is the config section name.
                    # name =

                    # The WeeWX unit to convert the data being published to.
                    # Default is None.
                    # unit =

                    # Controls if data with a value of 'None' should be published.
                    # The default is false.
                    publish_none_value = false

                    # Controls if the WeewX unit label should be append to the data being published.
                    # The default is true.
                    append_unit_label = true

                    # The data type conversion to apply to the data being published.
                    # The default is 'string'.
                    conversion_type = string

                    # The formatting to apply to the data being published.
                    # The default is '%s'.
                    format_string = %s

[MQTTConfigHA]
    # --------------------------------------------------------------------------------
    # A MQTTPublish 'plugin' for Home Assistant MQTT Device Discovery.
    # For additional help on configuring see, https://weewx-mqtt.github.io/publish/plugins/homeassistantconfig/
    # --------------------------------------------------------------------------------

    # The plugin to be used.
    plugin = user.mqttconfigha.MQTTConfigHA

    # Whether the service is enabled or not.
    # Valid values: true or false
    # Default is true.
    enable = False

    # The MQTT qos when subscribing to the birth and lwt topics.
    # Valid values: 0, 1, 2
    # Default is 0
    qos = 0

    # The Home Assistant birth topic.
    # Default is homeassistant/status
    birth_topic = homeassistant/status

    # The Home Assistant birth payload.
    # Default is online.
    birth_payload = online

    # The Home Assistant lwt topic.
    # Default is homeassistant/status.
    lwt_topic = homeassistant/status

    # The Home Assistant lwt payload.
    # Default is offline.
    lwt_payload = offline

    # The Home Assistant discovery topic prefix.
    # Default is homeassistant.
    discovery_topic_prefix = homeassistant

    [[devices]]
        # The object_id of the device.
        [[[REPLACE_ME]]]

            # Whether the device is enabled or not.
            # Default is true.
            enable = false

            # https://www.home-assistant.io/integrations/sensor.mqtt/#device
            [[[[device]]]]
                # The hardware version of the device.
                # hw_version =

                # A list of IDs that uniquely identify the device. For example a serial number.
                # Default is the object_id of the device.
                # identifiers =

                # The manufacturer of the device.
                # manufacturer =

                # The model of the device.
                # model =

                # The firmware version of the device.
                # sw_version =

                # The serial number of the device.
                # serial_number =

                # The name of the device.
                name = REPLACE_ME

            # https://www.home-assistant.io/integrations/mqtt/#name
            [[[[origin]]]]
                # Software version of the application that supplies the discovered MQTT item.
                # sw_version =

                # Support URL of the application that supplies the discovered MQTT item.
                # support_url =

                # The name of the application that is the origin of the discovered MQTT item.
                name = REPLACE_ME

            # The topics for this Device.
            [[[[topics]]]]
                # The topic name that has the data to be published to Home Assistant.
                [[[[[REPLACE_ME]]]]]

[MQTTAggregateValues]
    # --------------------------------------------------------------------------------
    # A MQTTPublish 'plugin' to augment the WeeWX data being published with WeeWX aggregate values.
    # For additional help on configuring see, https://weewx-mqtt.github.io/publish/plugins/aggregatevalues/
    # --------------------------------------------------------------------------------

    # The plugin to be used.
    plugin = user.mqttaggregatevalues.MQTTAggregateValues

    # Whether the service is enabled or not.
    # Valid values: true or false
    # Default is true.
    enable = False

    [[topics]]
        # The name of the topic to add the aggregate values to.
        [[[REPLACE_ME]]]

            # The name of the observation in the MQTT payload.
            # This can be any name. For example: rainSumDay, outTempMinHour, etc
            [[[[REPLACE_ME]]]]
                # Turn aggregates on and off.
                # Default is true.
                enable = false

                # The WeeWX observation to aggregate, rain, outTemp, etc,
                observation =

                # The type of aggregation to perform.
                # See, https://www.weewx.com/docs/customizing.htm#aggregation_types
                aggregation =

                # The time period over which the aggregation shoulf occurr.
                # Valid values: hour, day, week, month, year, yesterday, last24hours, last7days, last31days, last366days
                period =

                # How often, in minutes, to recalculate the aggregate.
                # Default depends on the period.
                calculation_interval =

[MQTTArchiveValues]
    # --------------------------------------------------------------------------------
    # A MQTTPublish 'plugin' to augment the WeeWX loop data being published with WeeWX archive values.
    # For additional help on configuring see, https://weewx-mqtt.github.io/publish/plugins/archivevalues/
    # --------------------------------------------------------------------------------

    # The plugin to be used.
    plugin = user.mqttarchivevalues.MQTTArchiveValues

    # Whether the service is enabled or not.
    # Valid values: true or false
    # Default is true.
    enable = False

    [[topics]]
        # The name of the topic to add the archive values to.
        [[[REPLACE_ME]]]

            # A comma separated list of fields that are not to be added to the data being published.
            # ignore_fields =

            # A comma separated list of fields that are to be added to the data being published.
            # add_fields =

[MQTTMessageTracker]
    # --------------------------------------------------------------------------------
    # A MQTTPublish 'plugin' to track published MQTT messages in a WeeWX database.
    # For additional help on configuring see, https://weewx-mqtt.github.io/publish/plugins/messagetracker/
    # --------------------------------------------------------------------------------

    # The plugin to be used.
    plugin = user.mqttmessagetracker.MQTTMessageTracker

    # Whether the service is enabled or not.
    # Valid values: true or false
    # Default is true.
    enable = false

    # The WeeWX data binding that identifies the separate database to write to.
    # The install also adds the message_tracker_binding and message_tracker entries.
    # Required.
    data_binding = message_tracker_binding

    # Create the database if it does not exist.
    # Valid values: true or false
    # Default is true.
    create_database = true

    # The name of the table to create and write to.
    # Default is mqtt_message_tracker.
    table = mqtt_message_tracker

    # How long, in seconds, to keep a confirmed publish in topics that do not set
    # their own. Set to 0 to keep them forever.
    # Default is 604800 (7 days).
    confirmed_retention = 604800

    # How long, in seconds, to keep failed and unconfirmed rows in topics that do
    # not set their own. These are the messages a republish can still recover.
    # Set to 0 to keep them forever.
    # Default is 0.
    error_retention = 0

    # How often, in seconds, to check for rows to delete.
    # Set to 0 to disable automatic pruning; the startup sweep still runs.
    # Default is 3600.
    prune_interval = 3600

    # The maximum number of events to queue before they are dropped.
    # Default is 10000.
    queue_size = 10000

    # The maximum number of events to write in one transaction.
    # Default is 100.
    batch_size = 100

    # How long, in seconds, to keep an arrival that arrived before its send event.
    # Default is 60.
    pending_ttl = 60

    # How long, in seconds, to wait for the tracker thread to shut down.
    # Default is 10.
    shutdown_timeout = 10

    # Republish the messages that were not confirmed when the connection is (re)established.
    # Only the messages after the last confirmed publish on each topic are republished.
    # Automatic republishing is off until one of the triggers below is true.
    [[republish]]
        # Republish after the first successful connection.
        # Default is false.
        on_startup = false

        # Republish after a reconnect.
        # Default is false.
        on_reconnect = false

        # Republish every unconfirmed and failed message for the topic, including messages
        # that are older than the topic's last confirmed publish.
        # Default is false.
        include_before_last_success = false

    [[topics]]
        # The topics to track.
        # Only the topics listed here are tracked.
        [[[REPLACE_ME]]]
            # Turn tracking of this topic on and off.
            # Default is true.
            enable = false

            # How long, in seconds, to keep this topic's confirmed rows.
            # Set to 0 to keep them forever.
            # Default is the confirmed_retention option above.
            #confirmed_retention = 604800

            # How long, in seconds, to keep this topic's failed and unconfirmed rows.
            # Set to 0 to keep them forever.
            # Default is the error_retention option above.
            #error_retention = 0

[DataBindings]
    [[message_tracker_binding]]
        # MQTTMessageTracker keeps its messages in a database of its own
        # (mqtt_message_tracker.sdb), separate from the weather archive.
        database = message_tracker

[Databases]
    [[message_tracker]]
        # The database named by message_tracker_binding above. It uses the
        # SQLite settings of [DatabaseTypes], so it lands in the same
        # directory as the SQLite weather archive.
        database_name = mqtt_message_tracker.sdb
        database_type = SQLite

"""

def loader():
    """ Load and return the extension installer. """
    return MQTTPublishInstaller()


class MQTTPublishInstaller(ExtensionInstaller):
    """ The extension installer. """
    def __init__(self):

        install_dict = {
            'version': VERSION,
            'name': 'MQTTPublish',
            # add a leading space, so that long versions does not run into the description
            'description': ' Publish WeeWX data to a MQTT broker.',
            'author': "Rich Bell",
            'author_email': "bellrichm@gmail.com",
            'files': [('bin/user', ['bin/user/mqttpublish.py',
                                    'bin/user/mqtthaconfig.py',
                                    'bin/user/mqttconfigha.py',
                                    'bin/user/mqttaggregatevalues.py',
                                    'bin/user/mqttarchivevalues.py',
                                    'bin/user/mqttcommon.py',
                                    'bin/user/weewx_common.py',
                                    'bin/user/mqttmessagetracker.py',
                                    'bin/user/mqtttracker.py',
                                    ])]
        }

        mqttpublish_dict = configobj.ConfigObj(StringIO(MQTTPUBLISH_CONFIG))
        install_dict['config'] = mqttpublish_dict
        # ToDo: Better service group?
        install_dict['restful_services'] = 'user.mqttpublish.MQTTPublish'

        super().__init__(install_dict)
