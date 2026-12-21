#    Copyright (c) 2025-2026 Rich Bell <bellrichm@gmail.com>
#
#    See the file LICENSE.txt for your full rights.
#

"""
Publish to MQTT on loop or archive creation.
"""

import queue as Queue

import argparse
import copy
import datetime
import json
import logging
import multiprocessing
import os
import random
import signal
import sys
import threading
import time
import configobj
import paho.mqtt.client as mqtt

# When running 'standalone' in a package install or git 'install', need to know where the WeeWX modules are
bin_root = os.getenv('BIN_ROOT')
if bin_root is not None:
    sys.path.append(bin_root)

# And the mqttpublish module
user_root = os.getenv('USER_ROOT')
if user_root is not None:
    sys.path.append(user_root + '/..')

# pylint: disable=wrong-import-position
import weeutil
from weeutil.weeutil import to_bool, to_float, to_int, to_list, startOfInterval

import weewx
import weewx.defaults
from weewx.engine import StdService
from user import mqttcommon
from user import weewx_common
from user.weewx_common import ConfigValidator, apply_stop_on_validation_errors
# pylint: enable=wrong-import-position

# All the weewx-mqtt extensions ship their own copy of mqttcommon. Fail loudly when the
# loaded copy is older than this extension needs, instead of with a mysterious error later.
if getattr(mqttcommon, 'MQTTCOMMON_API', (0, 0)) < (1, 5):
    raise ImportError("user.mqttcommon is too old. An older weewx-mqtt extension likely overwrote it during"
                      " install; reinstall or upgrade all the weewx-mqtt extensions.")

# All the weewx-mqtt extensions ship their own copy of the shared configuration-validation core.
# Fail loudly when the loaded copy is older than this extension needs, instead of with a mysterious error later.
if getattr(weewx_common, 'WEEWX_COMMON_API', (0, 0)) < (1, 2):
    raise ImportError("user.weewx_common is too old. An older weewx-mqtt extension likely overwrote it during"
                      " install; reinstall or upgrade all the weewx-mqtt extensions.")

VERSION = "2.0.0-rc05a"

# How long the feeder waits for the worker to stop, and then after each signal it sends, in seconds.
PROCESSOR_SHUTDOWN_TIMEOUT = 5
PROCESSOR_SIGNAL_TIMEOUT = 1
# How long the feeder waits on the input queue before checking that the worker is still running, in seconds.
PROCESSOR_CHECK_INTERVAL = 5

CONFIG_SPEC_TEXT = """ \
[MQTTPublish]
    # Whether the service is enabled or not.
    # Valid values: true or false
    # Default is true.
    enable = false

    # Controls if validation errors raise an exception (stopping WeeWX from starting) or are only logged.
    # Default is false.
    stop_on_validation_errors = false

    # Controls the MQTT logging.
    # Valid values: true or false
    # Default is false.
    log_mqtt = false

    # The MQTT server.
    # Default is localhost.
    host = localhost

    # Maximum period in seconds allowed between communications with the broker.
    # Default is 60.
    keepalive = 60

    # The password for broker authentication.
    # Set both username and password, or neither, unless send_username_without_password is true.
    # Default is unset; leave both unset when the broker allows anonymous access.
    password =

    # The port to connect to.
    # Default is 1883.
    port = 1883

    # The protocol to use
    # Valid values: MQTTv31, MQTTv311, MQTTv5
    # Default is MQTTv311,
    protocol = MQTTv311

    # The username for broker authentication.
    # Set both username and password, or neither, unless send_username_without_password is true.
    # Default is unset; leave both unset when the broker allows anonymous access.
    username =

    # Send the username without a password.
    # Requires a non-empty username and an unset or empty password.
    # For example, some brokers expect an API key in the username field.
    # Default is false.
    send_username_without_password = false

    # A list of plugins for MQTTPublish.
    # Each entry must have a corresponding section, [plugin-name] in the weewx configuration file.
    # The plugin option in the [plugin-name] section must have a value.
    plugins =

    # Less common options follow

    # The WeeWX data_binding to use when calculating aggregates.
    # Default is wx_binding.
    data_binding = wx_binding

    # The clientid to connect with.
    # Default is MQTTPublish-xxxx.
    #    Where xxxx is a random number between 1000 and 9999.
    clientid =

    # The minimum number of seconds to wait between reconnect attempts.
    # Default is 1.
    min_delay = 1

    # The maximum number of seconds to wait between reconnect attempts.
    # Default is 120.
    max_delay = 120

    # The number of times to restart the publishing thread after an unexpected failure.
    # Default is 2.
    max_thread_restarts = 2

    # Controls if preparation and publishing is run in a separate thread or process.
    # Valid values: true or false
    # Default is false.
    multiprocess = false

    # The number of seconds to wait, when shutting down, for paho to confirm the messages
    # published by MQTTPublish that are still in flight.
    # Default is 2.
    wait_for_inflight = 2

    # The number of seconds to wait for the queue to have data to be processed.
    # Default is 5.
    wait_for_queue_element = 5

    # The number of seconds to wait for the publishing thread to shut down.
    # Default is 10.
    wait_for_thread_shutdown = 10

    # The following options set the default for the [[topics]] and can be overridden there.

    # The minimum amount of time, in minutes, between publication of the 'full set' of data.
    # Default is 0.
    minimum_interval = 0

    # The QOS level to publish to.
    # Default is 0.
    qos = 0

    # The MQTT retain flag.
    # Valid values: true or false
    # Default is false.
    retain = false

    # Allows one to 'tune' if a value should be considered equal to the previous published value.
    # Default is 0.
    suppression_threshold = 0

    # The format of the MQTT payload.
    # Valid values: individual, json, keyword
    # Default is json.
    type = json

    # The following options set the default for the [[[[fields]]]] and can be overridden there.

    # Controls if the WeeWX unit label should be appended to the data being published.
    # Valid values: true or false
    # Default is true.
    append_unit_label = true

    # The data type conversion to apply to the data being published.
    # Default is string.
    conversion_type = string

    # The formatting to apply to the data being published.
    # Default is None.
    format_string = None

    # The rounding to apply to the data being published.
    # It will only be applied to data type of float.
    # Default is None.
    round = None

    # Monitoring options follow.
    # Set to the logging level the information should be logged at.
    # Valid values: DEBUG, INFO, ERROR
    # Default is None, meaning that nothing is logged.

    # Used to monitor execution time of plugins that are run via the on_connect callback.
    monitor_on_connect = None

    # Used to monitor execution time of plugins that are run via the on_disconnect callback.
    monitor_on_disconnect = None

    # Used to monitor execution time of plugins that are run via the on_message callback.
    monitor_on_message = None

    # Used to monitor execution time of plugins that are run via the on_publish callback.
    monitor_on_publish = None

    # Used to monitor execution time of plugins that are run via the on_weewx_data callback.
    monitor_on_weewx_data = None

    # Used to monitor execution time of plugins that are run via the update_record callback.
    monitor_record_update = None

    # Used to monitor the size of the data queue and the time it takes to process each queue element.
    monitor_queue = None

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

    # The availability topic, used to publish the availability of MQTTPublish.
    # For additional information see, https://weewx-mqtt.github.io/publish/common-options/availability-topic/
    [[availability_topic]]
        # The topic that the availability status will be published on.
        # Default is 'status'.
        topic = 'status'

        # The message sent when MQTTPublish comes online.
        # Default is 'online'.
        online_payload = 'online'

        # The message sent when MQTTPublish goes offline.
        # Default is 'offline'.
        offline_payload = 'offline'

    # The topics to publish.
    # For additional information see, https://weewx-mqtt.github.io/publish/common-options/topics/
    [[topics]]
        # The first topic to publish.
        # For additional information see, https://weewx-mqtt.github.io/publish/common-options/topics/topic-name/
        [[[REPLACE_ME]]]
            # Controls if the topic is published.
            # Valid values: true or false
            # Default is true.
            publish = true

            # The WeeWX event binding.
            # Valid values: loop, archive, loop, archive
            # Default is archive, loop.
            binding = archive, loop

            # Units for data published to this topic.
            # Valid values: US, METRIC, METRICWX.
            # For more information see, http://weewx.com/docs/customizing.htm#units
            # Default is US.
            unit_system = US

            # Less common options follow

            # A comma separated list of fields that are not published.
            # This is a short hand notation for having to configure each field and setting ignore = True in its section.
            ignore_fields =

            # A comma separated list of fields that are to be published.
            # This is a short hand notation for having to configure each field and setting ignore = False in its section.
            publish_fields =

            # The minimum amount of time, in minutes, between publication of the 'full set' of data.
            minimum_interval = 0

            # The QOS level to publish to.
            qos = 0

            # The MQTT retain flag.
            retain = false

            # Allows one to 'tune' if a value should be considered equal to the previous published value.
            suppression_threshold = 0

            # The format of the MQTT payload.
            # Valid values: individual, json, keyword
            type = json

            # These options set the default value for the fields of this topic.

            # Controls if the WeeWX unit label should be appended to the data being published.
            append_unit_label = true

            # The data type conversion to apply to the data being published.
            conversion_type = string

            # The formatting to apply to the data being published.
            format_string = None

            # Controls if the field should be ignored (not published).
            ignore = false

            # Controls if data with a value of None should be published.
            publish_none_value = false

            # The rounding to apply to the data being published.
            round = None

            # The fields to publish.
            # For additional information see, https://weewx-mqtt.github.io/publish/common-options/topics/topic-name/fields/
            [[[[fields]]]]
                # The first field to publish.
                # For additional information see, https://weewx-mqtt.github.io/publish/common-options/topics/topic-name/fields/field-name/
                [[[[[REPLACE_ME]]]]]
                    # The WeeWX name of the data to be published.
                    # Default is the config section name.
                    name =

                    # The WeeWX unit to convert the data being published to.
                    # Default is None.
                    unit =

                    # Controls if the WeeWX unit label should be appended to the data being published.
                    append_unit_label = true

                    # The data type conversion to apply to the data being published.
                    conversion_type = string

                    # The formatting to apply to the data being published.
                    format_string = None

                    # Controls if the field should be ignored (not published).
                    ignore = false

                    # Controls if data with a value of None should be published.
                    publish_none_value = false

                    # The rounding to apply to the data being published.
                    round = None

                    # Allows one to 'tune' if a value should be considered equal to the previous published value.
                    suppression_threshold = 0
"""


# Kept as a module alias so callers and tests keep their existing patch point.
log_direct = mqttcommon.log_direct


def setup_logging(logging_level, config_dict):
    """ Setup logging for running in standalone mode."""
    if logging_level:
        weewx.debug = logging_level

    weeutil.logger.setup('wee_MQTTPublish', config_dict)


def queue_size(queue):
    """ The number of items in the queue, or None where the platform cannot say.

        multiprocessing.Queue.qsize() raises NotImplementedError where the platform has
        no sem_getvalue, as macOS does, so a size is treated as unknown there rather
        than allowed to stop the publishing thread. """
    try:
        return queue.qsize()
    except NotImplementedError:
        return None


def queue_size_text(size):
    """ The queue size for a log message. """
    return 'unknown' if size is None else str(size)


def exit_code_text(exit_code):
    """ The exit code of a process for a log message, naming the signal when one ended it. """
    if exit_code is not None and exit_code < 0:
        return f"{exit_code} ({signal.strsignal(-exit_code)})"
    return str(exit_code)


def _validate_username_only_authentication(service_dict):
    """ Validate the opt-in username-only authentication settings. """
    try:
        username_only = to_bool(service_dict.get('send_username_without_password', False))
    except ValueError as exception:
        raise ValueError("Invalid 'send_username_without_password' option; expected a boolean.") from exception
    if username_only:
        mqttcommon.validate_username_only(service_dict.get('username'), service_dict.get('password'))
    return username_only


def mqtt_connection_options(service_dict, default_clientid=None):
    """ The MQTT connection options, shared by the service and the tools. """
    username_only = _validate_username_only_authentication(service_dict)
    return {
        'host': service_dict.get('host', 'localhost'),
        'port': to_int(service_dict.get('port', 1883)),
        'keepalive': to_int(service_dict.get('keepalive', 60)),
        'username': service_dict.get('username') or None,
        'password': service_dict.get('password') or None,
        'send_username_without_password': username_only,
        'clientid': service_dict.get('clientid', default_clientid or
                                     f'MQTTPublish-{random.randint(1000, 9999)}'),  # NOSONAR - just need a unique id
        'protocol': mqttcommon.parse_protocol(service_dict.get('protocol', 'MQTTv311')),
        'tls': service_dict.get('tls'),
        'min_delay': to_int(service_dict.get('min_delay', 1)),
        'max_delay': to_int(service_dict.get('max_delay', 120)),
    }

class MQTTPlugin():  # pylint: disable=too-few-public-methods
    """ Common plugin initialization. """

    # The optional ConfigValidator for this plugin's section. The configurator runs it when it is
    # set and falls back to a presence-only check when it is None, so third-party plugins need
    # nothing extra.
    configuration = None

    def __init__(self, logger_queue, name, plugin_dict):
        self.logger_queue = logger_queue
        self.plugin_dict = weeutil.config.deep_copy(plugin_dict)
        self.enabled = to_bool(self.plugin_dict.get('enable', True))
        self.name = self.__class__.__name__

        if not self.enabled:
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None, f"Plugin {name} is not enabled."))

class PluginManager():
    """ Manage the plugin callbacks. """
    def __init__(self, logger, monitor_config, mqtt_dict, topics, weewx_dict):  # pylint: disable=too-many-arguments
        self.logger = logger
        self.monitor_config = monitor_config
        self.mqtt_dict = mqtt_dict
        self.topics = topics
        self.weewx_dict = weewx_dict
        self.plugins = {}
        self.callbacks = {
            'on_weewx_data': {
                'immediate': {},
                'delay': {}
            },
            'on_mqtt_connect': {
                'immediate': {},
                'delay': {}
            },
            'on_mqtt_disconnect': {
                'immediate': {},
                'delay': {}
            },
            'on_mqtt_message': {
                'immediate': {},
                'delay': {}
            },
            'on_mqtt_publish': {
                'immediate': {},
                'delay': {}
            },
            'mqtt_publish': {
                'immediate': {},
                'delay': {}
            },
            'update_record': {
                'immediate': {},
                'delay': {}
            },
        }

    def create_plugin(self, name, plugin_name, plugin_dict):
        """ Create the plugin. """
        self.plugins[name] = {}
        plugin_class = weeutil.weeutil.get_object(plugin_name)
        plugin = plugin_class(self.logger, self.monitor_config, plugin_name,
                              plugin_dict, self.mqtt_dict, self.topics, self.weewx_dict)
        self.plugins[name]['plugin'] = plugin
        callbacks = plugin.get_callbacks()
        for callback in callbacks:
            for callback_name in callback:
                timing = callback[callback_name]['timing']
                self.callbacks[callback_name][timing][name] = callback[callback_name]['callback']

    def shutdown(self):
        """ Shut down the plugins that need it. """
        for name, plugin_dict in self.plugins.items():
            plugin = plugin_dict.get('plugin')
            if plugin is None:
                continue
            shutdown = getattr(plugin, 'shutdown', None)
            if shutdown is None:
                continue
            try:
                shutdown()
            except Exception as exception:  # pylint: disable=broad-exception-caught
                self.logger.put(mqttcommon.Logger.create_entry(
                    self.__class__.__name__, 'ERROR', None,
                    f"Unable to shut down plugin {name}: {exception}."))

class Publisher:  # pylint: disable=too-many-instance-attributes
    """ Managing publishing to MQTT. """

    def __init__(self, logger_queue, plugin_manager, publisher, mqtt_config, monitor_config, *, api=None):  # pylint: disable=R0913
        # Defaults to the variant the protocol selects.
        self.api = self._resolve_api(mqtt_config['protocol'], api)

        self.logger_queue = logger_queue
        self.plugin_manager = plugin_manager
        self.connected = False
        self.inflight = mqttcommon.PublishTracker()
        self.mqtt_logger = mqttcommon.PAHO_LOG_LEVELS
        self.name = self.__class__.__name__

        self.publisher = publisher
        self.mqtt_config = mqtt_config

        self.monitor_on_message = monitor_config['monitor_on_message']
        self.monitor_on_connect = monitor_config['monitor_on_connect']
        self.monitor_on_disconnect = monitor_config['monitor_on_disconnect']
        self.monitor_on_publish = monitor_config['monitor_on_publish']

        self.client = self.get_client(mqtt_config['clientid'], mqtt_config['protocol'])
        self.set_callbacks(mqtt_config['log_mqtt'])

        mqttcommon.apply_credentials(self.client, mqtt_config['username'], mqtt_config['password'],
                                     username_only=mqtt_config.get('send_username_without_password', False))

        tls_dict = mqtt_config.get('tls')
        if tls_dict and to_bool(tls_dict.get('enable', True)):
            self._config_tls(tls_dict)

        self.lwt_dict = mqtt_config.get('lwt')
        if self.lwt_dict is not None and to_bool(self.lwt_dict.get('enable', True)):
            topic = self.lwt_dict.get('topic', 'status')
            payload = self.lwt_dict.get('offline_payload', 'offline')
            qos = to_int(self.lwt_dict.get('qos', 0))
            retain = to_bool(self.lwt_dict.get('retain', True))
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                                 f"Enabling LWT: topic: {topic}, payload: {payload}, "
                                                                 f"qos: {qos}, retain: {retain}"))
            self.client.will_set(topic=topic, payload=payload, qos=qos, retain=retain)

        self._connect()

    @staticmethod
    def _resolve_api(protocol, api):
        ''' Resolve the paho mqtt api variant to use. '''
        if api is None:
            api = mqttcommon.select_api(protocol)
        if api == mqttcommon.API_V1 and protocol not in mqttcommon.MQTT3_PROTOCOLS:
            raise ValueError(f"Invalid protocol, {protocol}.")

        return api

    def _connect(self):
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                             f"Connecting to {self.mqtt_config['host']}:"
                                                             f"{self.mqtt_config['port']}."))

        mqttcommon.configure_reconnect_delay(self.client,
                                             min_delay=self.mqtt_config['min_delay'],
                                             max_delay=self.mqtt_config['max_delay'])

        try:
            self.connect_async(self.mqtt_config['host'], self.mqtt_config['port'],
                               self.mqtt_config['keepalive'])
        except Exception as exception:  # want to catch all pylint: disable=broad-exception-caught
            # paho rejects the connection options here. A broker that is down is not an
            # exception: paho's network loop retries it like any later reconnect.
            self.logger_queue.put(mqttcommon.Logger.create_entry(
                self.name, 'ERROR', None,
                f"MQTT connect failed with {type(exception)} and reason {exception}."))
            # A rejected connection option is fatal for this worker. The service
            # restarts it, and stops WeeWX when the restart budget is spent.
            self.publisher.process = False
            return

        # The network loop owns the first connection and every reconnect.
        self.client.loop_start()

    def _config_tls(self, tls_dict):
        """ Configure TLS."""
        def format_error(option, value):
            return f"Invalid '{option}', {value}."

        mqttcommon.configure_tls(self.client, tls_dict, format_error=format_error)

    def publish_message(self, time_stamp, qos, retain, topic, data):  # pylint: disable=too-many-arguments
        """ Publish the message. """
        payload = data
        data_type = type(data)
        if data is not None and data_type not in (str, bytearray, int, float):
            payload = json.dumps(data)

        # The mid and rc are only known after paho accepts the publish.
        callback_args = [self.client, None, None, topic, payload, qos, retain, time_stamp]
        self._run_mqtt_publish_callbacks(callback_args, 'immediate')

        start_time = time.time()
        mqtt_message_info = self.client.publish(topic, payload, qos=qos, retain=retain)

        callback_args[1] = mqtt_message_info.mid
        callback_args[2] = int(mqtt_message_info.rc)
        self._run_mqtt_publish_callbacks(callback_args, 'delay')
        self.track_inflight(mqtt_message_info, qos)

        self.logger_queue.put(mqttcommon.Logger.create_entry(
            self.name, 'DEBUG', None,
            (f"At {int(time.time())} publishing: {int(time_stamp)}"
             f" {mqtt_message_info.mid} {qos} {topic} took {time.time() - start_time}")))

        # A publish while disconnected is not a failure in its own right: at QoS 0 paho
        # drops the message, which is what at-most-once permits, and at QoS > 0 it queues
        # the message for the network loop to send after reconnecting. Any other reason
        # paho refused the publish is one it cannot recover from.
        if mqtt_message_info.rc not in (mqtt.MQTT_ERR_SUCCESS, mqtt.MQTT_ERR_NO_CONN):
            self.logger_queue.put(mqttcommon.Logger.create_entry(
                self.name, 'ERROR', None,
                (f"The publish of {topic} failed: "
                 f"{mqtt.error_string(mqtt_message_info.rc)}")))

    def _run_mqtt_publish_callbacks(self, callback_args, timing):
        """ Run the mqtt_publish plugin callbacks for one timing group.

            The immediate group runs before paho is handed the message, so its
            mid and rc are None. The delay group runs after, with both set. """
        if self.plugin_manager is None:
            return
        for plugin_name in self.plugin_manager.callbacks['mqtt_publish'][timing]:
            self.plugin_manager.callbacks['mqtt_publish'][timing][plugin_name](*callback_args)

    def track_inflight(self, mqtt_message_info, qos):
        """ Remember a publish so shutdown can wait for paho to confirm it.

            A QoS > 0 message paho refused while disconnected is queued rather
            than dropped, and the network loop sends it after reconnecting, so
            it waits like a publish paho accepted. """
        if mqtt_message_info.rc != mqtt.MQTT_ERR_SUCCESS and not (
                mqtt_message_info.rc == mqtt.MQTT_ERR_NO_CONN and qos > 0):
            return
        self.inflight.add(mqtt_message_info)

    def _prune_inflight(self):
        """ Drop publishes paho has already confirmed. """
        self.inflight.prune()

    def wait_for_inflight_messages(self, timeout):
        """ Wait up to timeout seconds for paho to confirm in-flight publishes. """
        mqttcommon.wait_for_inflight(self.inflight, timeout)

    def get_client(self, client_id, protocol):
        ''' Get the MQTT client. '''
        return mqttcommon.create_client(self.api,
                                        client_id=client_id,
                                        protocol=protocol,
                                        clean_session=True)

    def set_callbacks(self, log_mqtt):
        ''' Setup the MQTT callbacks. '''
        self.client.on_connect = mqttcommon.adapt_callback(self.api, 'on_connect', self.on_connect)
        self.client.on_disconnect = mqttcommon.adapt_callback(self.api, 'on_disconnect', self.on_disconnect)
        self.client.on_publish = mqttcommon.adapt_callback(self.api, 'on_publish', self.on_publish)
        self.client.on_message = self.on_message

        if log_mqtt:
            self.client.on_log = self.on_log

    def connect_async(self, host, port, keepalive):
        ''' Start connecting to the MQTT server. '''
        mqttcommon.connect_async(self.client, self.api, host=host, port=port, keepalive=keepalive, clean_start=True)

    def on_log(self, _client, _userdata, level, msg):
        """ The on_log callback. """
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.mqtt_logger.get(level, None), None, f"MQTT log: {msg}"))

    def on_connect(self, client, userdata, flags, rc, properties):  # pylint: disable=too-many-arguments
        """ The on_connect callback. """
        # https://pypi.org/project/paho-mqtt/#on-connect
        if int(rc) != 0:
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'ERROR', None,
                                                                 f"Connection refused with result code {int(rc)}, "
                                                                 f"{mqttcommon.reason_code_string(self.api, 'on_connect', rc)}"))
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'ERROR', None,
                                                                 f"Connection flags: {str(flags)}."))
            return

        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                             f"Connected with result code {int(rc)}, "
                                                             f"{mqttcommon.reason_code_string(self.api, 'on_connect', rc)}"))

        self._handle_connect_success((client, userdata, flags, rc, properties))

    def on_disconnect(self, client, userdata, rc, properties):
        """ The on_disconnect callback. """
        # https://pypi.org/project/paho-mqtt/#on-disconnect
        # rc is 0 for a requested disconnect; anything else was unexpected.
        self._handle_disconnect((client, userdata, rc, properties))

    def on_publish(self, client, userdata, mid, properties):
        """ The on_publish callback. """
        time_stamp = "          "
        qos = ""
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'DEBUG', None,
                                                             f"At {int(time.time())} published: {time_stamp} {mid} {qos}"))

        run_time = 0
        for plugin_name in self.plugin_manager.callbacks['on_mqtt_publish']['immediate']:
            start_time = time.time()
            self.plugin_manager.callbacks['on_mqtt_publish']['immediate'][plugin_name](client, userdata, mid, properties)
            delta_time = time.time() - start_time
            run_time += delta_time
            self.logger_queue.put(mqttcommon.Logger.create_entry(
                self.name, self.monitor_on_publish, None,
                (f"monitor: {delta_time:<12.10f} on_publish (immediate) {plugin_name} {mid}")))

        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_on_publish, None,
                                                             (f"monitor: {run_time:<12.10f} on_publish (immediate)")))

        run_time = 0
        for plugin_name in self.plugin_manager.callbacks['on_mqtt_publish']['delay']:
            start_time = time.time()
            self.plugin_manager.callbacks['on_mqtt_publish']['delay'][plugin_name](client, userdata, mid, properties)
            delta_time = time.time() - start_time
            run_time += delta_time
            self.logger_queue.put(mqttcommon.Logger.create_entry(
                self.name, self.monitor_on_publish, None,
                (f"monitor: {delta_time:<12.10f} on_publish (delay) {plugin_name} {mid}")))

        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_on_publish, None,
                                                             (f"monitor: {run_time:<12.10f} on_publish (delay)")))

    def _publish_lwt_online(self):
        """ Publish the LWT 'online' message, when lwt is configured. """
        if self.lwt_dict is not None and to_bool(self.lwt_dict.get('enable', True)):
            qos = to_int(self.lwt_dict.get('qos', 0))
            mqtt_message_info = self.client.publish(topic=self.lwt_dict.get('topic', 'status'),
                                                    payload=self.lwt_dict.get('online_payload', 'online'),
                                                    qos=qos,
                                                    retain=to_bool(self.lwt_dict.get('retain', True)))
            self.track_inflight(mqtt_message_info, qos)

    def publish_lwt_offline(self):
        """ Publish the LWT 'offline' message, when lwt is configured. """
        if self.lwt_dict is not None and to_bool(self.lwt_dict.get('enable', True)):
            qos = to_int(self.lwt_dict.get('qos', 0))
            mqtt_message_info = self.client.publish(topic=self.lwt_dict.get('topic', 'status'),
                                                    payload=self.lwt_dict.get('offline_payload', 'offline'),
                                                    qos=qos,
                                                    retain=to_bool(self.lwt_dict.get('retain', True)))
            self.track_inflight(mqtt_message_info, qos)

    def _run_connect_callbacks(self, callback_args, timing):
        """ Run the on_mqtt_connect plugin callbacks for one timing group. """
        run_time = 0
        for plugin_name in self.plugin_manager.callbacks['on_mqtt_connect'][timing]:
            start_time = time.time()
            self.plugin_manager.callbacks['on_mqtt_connect'][timing][plugin_name](*callback_args)
            delta_time = time.time() - start_time
            run_time += delta_time
            self.logger_queue.put(mqttcommon.Logger.create_entry(
                self.name, self.monitor_on_connect, None,
                (f"monitor: {delta_time:<12.10f} on_connect ({timing}) {plugin_name}")))
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_on_connect, None,
                                                             (f"monitor: {run_time:<12.10f} on_connect ({timing})")))

    def _run_disconnect_callbacks(self, callback_args, timing):
        """ Run the on_mqtt_disconnect plugin callbacks for one timing group. """
        if self.plugin_manager is None:
            return
        run_time = 0
        for plugin_name in self.plugin_manager.callbacks['on_mqtt_disconnect'][timing]:
            start_time = time.time()
            self.plugin_manager.callbacks['on_mqtt_disconnect'][timing][plugin_name](*callback_args)
            delta_time = time.time() - start_time
            run_time += delta_time
            self.logger_queue.put(mqttcommon.Logger.create_entry(
                self.name, self.monitor_on_disconnect, None,
                f"monitor: {delta_time:<12.10f} on_disconnect ({timing}) {plugin_name}"))
        self.logger_queue.put(mqttcommon.Logger.create_entry(
            self.name, self.monitor_on_disconnect, None,
            f"monitor: {run_time:<12.10f} on_disconnect ({timing})"))

    def _handle_connect_success(self, callback_args):
        """ The connection succeeded. Run the common processing.
            callback_args is the paho callback tuple: (client, userdata, flags, rc, properties). """
        flags = callback_args[2]
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None, f"Connection flags: {str(flags)}."))

        self._run_connect_callbacks(callback_args, 'immediate')

        self._publish_lwt_online()

        self._run_connect_callbacks(callback_args, 'delay')

        self.connected = True

    def _handle_disconnect(self, callback_args):
        """ The connection was lost, or a disconnect was requested. Mark as not connected. """
        rc = callback_args[2]
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO' if int(rc) == 0 else 'ERROR', None,
                                                             f"Disconnected with result code {int(rc)}, "
                                                             f"{mqttcommon.reason_code_string(self.api, 'on_disconnect', rc)}"))

        # As of 1.6.1, Paho MQTT cannot have a callback invoke a second callback. So we won't reconnect here.
        # Because that would cause the on_connect callback to be called. Instead we will just mark as not connected.
        # Paho's network loop thread handles the reconnection.
        self.connected = False

        self._run_disconnect_callbacks(callback_args, 'immediate')
        self._run_disconnect_callbacks(callback_args, 'delay')

    def on_message(self, client, userdata, msg):
        """ The on_message callback. """
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'DEBUG', None, f"Received: {userdata} {msg}"))

        run_time = 0
        for plugin_name in self.plugin_manager.callbacks['on_mqtt_message']['immediate']:
            start_time = time.time()
            self.plugin_manager.callbacks['on_mqtt_message']['immediate'][plugin_name](client, userdata, msg)
            delta_time = time.time() - start_time
            run_time += delta_time
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_on_message, None,
                                                                 (f"monitor: {delta_time:<12.10f} on_message (immediate) "
                                                                  f"{plugin_name}  {msg}")))
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_on_message, None,
                                                             (f"monitor: {run_time:<12.10f} on_message (immediate)")))

        run_time = 0
        for plugin_name in self.plugin_manager.callbacks['on_mqtt_message']['delay']:
            start_time = time.time()
            self.plugin_manager.callbacks['on_mqtt_message']['delay'][plugin_name](client, userdata, msg)
            delta_time = time.time() - start_time
            run_time += delta_time
            self.logger_queue.put(mqttcommon.Logger.create_entry(
                self.name, self.monitor_on_message, None,
                (f"monitor: {delta_time:<12.10f} on_message (delay) {plugin_name} {msg}")))

        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_on_message, None,
                                                             (f"monitor: {run_time:<12.10f} on_message (delay)")))

class MQTTPublishConfiguration(ConfigValidator):  # pylint: disable=too-few-public-methods
    """ Manage the MQTTPublish configuration. """

    root_section = 'MQTTPublish'
    spec_template_name = 'REPLACE_ME'
    required_sentinel = 'REPLACE_ME'
    templated_section_name = 'topics'
    reserved_subsection_name = None
    reserved_subsection_key = None
    nested_templated_section_name = 'fields'
    # [[plugins]] is handled by MQTTPublish._configure_plugins, which still honors the section.
    carve_out_sections = ('plugins',)

    deprecated_options = {
        'PublishWeeWX': {
            'deprecated_severity': 'ERROR',
            'deprecated_msg': "'PublishWeeWX' is deprecated, move its options to the top level '[MQTTPublish]'.",
        },
        'lwt': {
            'deprecated_severity': 'ERROR',
            'deprecated_msg': "'[[lwt]]' is deprecated, use '[[availability_topic]]'.",
        },
        'topics': {
            'aggregates': {
                'deprecated_severity': 'ERROR',
                'deprecated_msg': ("'[aggregates]' is deprecated, it has moved to a plugin, "
                                   "see https://weewx-mqtt.github.io/publish/plugins/aggregatevalues/."),
            },
        },
        'max_retries': {
            'deprecated_severity': 'WARN',
            'deprecated_msg': "'max_retries' is deprecated, it is no longer used.",
        },
        'wait_between_retries': {
            'deprecated_severity': 'WARN',
            'deprecated_msg': "'wait_between_retries' is deprecated, it is no longer used.",
        },
        'wait_for_connection': {
            'deprecated_severity': 'WARN',
            'deprecated_msg': "'wait_for_connection' is deprecated, it is no longer used.",
        },
        'binding': {
            'deprecated_severity': 'WARN',
            'deprecated_msg': "'binding' is deprecated, it is no longer used.",
        },
    }

    def __init__(self):
        self.config_spec = configobj.ConfigObj(CONFIG_SPEC_TEXT.splitlines())

    def _validate_templated_subsection(self, parent, hierarchy, section, *,
                                       section_configspec, section_deprecated_options,
                                       error_msgs, warn_msgs, reserved_subsection_name=None):
        # pylint: disable=too-many-arguments
        # Topic level deprecated options live on [[topics]], not on its template.
        self.validate(parent, hierarchy, section,
                      section_configspec=section_configspec,
                      section_deprecated_options=self.deprecated_options.get(self.templated_section_name, {}),
                      error_msgs=error_msgs,
                      warn_msgs=warn_msgs)

    def _validate_nested_templated_subsection(self, parent, hierarchy, section, subsection, *,
                                              section_configspec, section_deprecated_options,
                                              error_msgs, warn_msgs):
        # pylint: disable=too-many-arguments
        self.validate(subsection, hierarchy, section[subsection],
                      section_configspec=section_configspec[self.spec_template_name],
                      section_deprecated_options=section_deprecated_options,
                      error_msgs=error_msgs,
                      warn_msgs=warn_msgs)

class MQTTPublish(StdService):  # pylint: disable=too-many-instance-attributes
    """ A service to publish WeeWX loop and/or archive data to MQTT. """
    def __init__(self, engine, config_dict):
        super().__init__(engine, config_dict)
        self.name = self.__class__.__name__

        service_dict = config_dict.get('MQTTPublish', {})
        username_only = _validate_username_only_authentication(service_dict)

        # The logger starts the thread that logs queued messages, so its queue has to exist first.
        self.multiprocess = to_bool(service_dict.get('multiprocess', False))
        self.logger_queue = self._create_logger_queue()

        self.logger = mqttcommon.Logger(self.name, log_queue=self.logger_queue, log_name=__name__)

        self.plugins = self._configure_plugins(config_dict, service_dict)

        exclude_keys = ['password']
        if username_only:
            exclude_keys.append('username')
        sanitized_service_dict = {k: service_dict[k] for k in set(service_dict.keys()) - set(exclude_keys)}
        self.logger.debug(None, f"Sanitized configuration (removed: {', '.join(exclude_keys)}): "
                                f"{sanitized_service_dict}.")

        self.enable = to_bool(service_dict.get('enable', True))
        if not self.enable:
            self.logger.info(None, "Not enabled, exiting.")
            return

        # Report deprecated and unknown options before anything is configured from them.
        self._validate_configuration(service_dict)

        self.logger.log_environment(config_dict, VERSION)

        data_binding = service_dict.get('data_binding', 'wx_binding')
        self.manager_dict = weewx.manager.get_manager_dict_from_config(config_dict, data_binding)

        self.weewx_dict = self._configure_weewx_dict(engine, config_dict)

        self.topics_loop, self.topics_archive, binding = self.configure_topics(service_dict)

        self.mqtt_config, self.monitor_config = self._configure_mqtt(service_dict)

        self.max_thread_restarts = to_int(service_dict.get('max_thread_restarts', 2))
        self.thread_restarts = 0

        self.wait_for_thread_shutdown = to_int(service_dict.get('wait_for_thread_shutdown', 10))

        self.data_queue = Queue.Queue()
        # Everything the queue processor needs, other than the queues it reads from and logs to.
        self.processor_config = {
            'plugins': self.plugins,
            'weewx_dict': self.weewx_dict,
            'manager_dict': self.manager_dict,
            'mqtt_config': self.mqtt_config,
            'monitor_config': self.monitor_config,
            'topics_loop': self.topics_loop,
            'topics_archive': self.topics_archive,
        }
        if self.multiprocess:
            self._thread = PublishWeeWXProcess(self.logger_queue,
                                               self.data_queue,
                                               self.processor_config)
        else:
            self._thread = PublishWeeWXThread(self.logger_queue,
                                              self.data_queue,
                                              self.processor_config)

        self.thread_start()

        if 'archive' in binding:
            self.bind(weewx.NEW_ARCHIVE_RECORD, self.new_archive_record)

        if 'loop' in binding:
            self.bind(weewx.NEW_LOOP_PACKET, self.new_loop_packet)

    def _create_logger_queue(self):
        """ Create the queue the LoggerThread drains.
            In multiprocess mode it has to be a multiprocessing.Queue, the queue processor
            puts into it from a child process. """
        if self.multiprocess:
            return multiprocessing.Queue()

        return Queue.Queue()

    def _configure_plugins(self, config_dict, service_dict):
        """ Configure the plugins. """
        plugins = service_dict.get('plugins', [])
        if isinstance(plugins, dict):
            self.logger.error(None,
                              ("'[[plugins]]' is deprecated, "
                               "see https://weewx-mqtt.github.io/publish/plugins/."))
            return plugins

        self.logger.info(None, f"Plugins: {to_list(plugins)}.")
        configured_plugins = configobj.ConfigObj({})
        for plugin in to_list(plugins):
            if plugin not in config_dict:
                self.logger.error(None, f"{plugin} is missing its configuration section.")
            else:
                configured_plugins[plugin] = config_dict[plugin]
        return configured_plugins

    def _configure_weewx_dict(self, engine, config_dict):
        """ Configure the weewx dictionary that is handed to the plugins. """
        weewx_dict = {}
        # ToDo: Fix this hack to get more information to certain plugins
        weewx_dict['engine'] = engine
        weewx_dict['config_dict'] = config_dict
        weewx_dict['stn_info'] = engine.stn_info
        weewx_dict['manager_dict'] = self.manager_dict
        weewx_dict['defaults'] = weeutil.config.deep_copy(weewx.defaults.defaults)
        weewx_dict['defaults'].interpolation = False
        if 'Defaults' in config_dict.get('StdReport', {}):
            weeutil.config.merge_config(weewx_dict['defaults'], config_dict['StdReport']['Defaults'])
        return weewx_dict

    def _validate_configuration(self, service_dict):
        """ Check the configuration structure, reporting unknown and deprecated options. """
        configuration = MQTTPublishConfiguration()
        error_msgs = []
        warn_msgs = []
        configuration.validate(MQTTPublishConfiguration.root_section,
                               "",
                               service_dict,
                               section_configspec=configuration.config_spec[MQTTPublishConfiguration.root_section],
                               section_deprecated_options=MQTTPublishConfiguration.deprecated_options,
                               error_msgs=error_msgs,
                               warn_msgs=warn_msgs)

        # Unknown options were ignored before the shared validator, so stopping on them is opt-in;
        # set 'stop_on_validation_errors = true' to stop WeeWX from starting instead of logging.
        apply_stop_on_validation_errors(service_dict, error_msgs,
                                        warn_msgs=warn_msgs,
                                        read=lambda cfg: cfg.get('stop_on_validation_errors', False),
                                        to_bool=to_bool,
                                        on_warn=lambda msg: self.logger.info(None, msg),
                                        on_error=lambda msg: self.logger.error(None, msg),
                                        raise_error=ValueError)

    def _configure_mqtt(self, service_dict):
        """ Configure the mqtt connection and monitoring options. """
        mqtt_config = mqtt_connection_options(service_dict)
        mqtt_config['wait_for_queue_element'] = to_int(service_dict.get('wait_for_queue_element', 5))
        mqtt_config['wait_for_inflight'] = to_int(service_dict.get('wait_for_inflight', 2))
        mqtt_config['log_mqtt'] = to_bool(service_dict.get('log_mqtt', False))

        mqtt_config['lwt'] = service_dict.get('availability_topic', {})

        exclude_keys = ['password']
        if mqtt_config['send_username_without_password']:
            exclude_keys.append('username')
        sanitized_mqtt_config = {k: mqtt_config[k] for k in set(mqtt_config.keys()) - set(exclude_keys)}
        self.logger.debug(None, f"Sanitized MQTT configuration (removed: {', '.join(exclude_keys)}): "
                                f"{sanitized_mqtt_config}.")
        if mqtt_config['send_username_without_password']:
            self.logger.info(None, "MQTT authentication: username without a password (username hidden).")

        monitor_config = {
            'monitor_queue': service_dict.get('monitor_queue'),
            'monitor_record_update': service_dict.get('monitor_record_update'),
            'monitor_on_weewx_data': service_dict.get('monitor_on_weewx_data'),
            'monitor_on_message': service_dict.get('monitor_on_message'),
            'monitor_on_connect': service_dict.get('monitor_on_connect'),
            'monitor_on_disconnect': service_dict.get('monitor_on_disconnect'),
            'monitor_on_publish': service_dict.get('monitor_on_publish'),
        }
        return mqtt_config, monitor_config

    def configure_fields(self, fields_dict, field_defaults):
        """ Configure the fields. """
        fields = {}
        if fields_dict:
            for field in fields_dict.sections:
                fields[field] = {}
                field_dict = fields_dict.get(field, {})
                fields[field]['name'] = field_dict.get('name', field)
                fields[field]['unit'] = field_dict.get('unit', None)

                fields[field]['ignore'] = to_bool(field_dict.get('ignore', field_defaults['ignore']))
                fields[field]['publish_none_value'] = to_bool(
                    field_dict.get('publish_none_value', field_defaults['publish_none_value']))
                fields[field]['append_unit_label'] = to_bool(
                    field_dict.get('append_unit_label', field_defaults['append_unit_label']))
                fields[field]['conversion_type'] = field_dict.get('conversion_type', field_defaults['conversion_type'])
                fields[field]['round'] = to_int(field_dict.get('round', field_defaults['round']))
                fields[field]['format_string'] = field_dict.get('format_string', field_defaults['format_string'])

        return fields

    def configure_topics(self, service_dict):
        """ Configure the topics. """

        if 'topics' not in service_dict:
            raise ValueError("[[topics]] is required.")

        topics_loop = {}
        topics_archive = {}
        event_binding = {}
        for topic in service_dict['topics'].sections:
            loop_config, archive_config = self._configure_topic(service_dict, topic)
            if loop_config is not None:
                topics_loop[topic] = loop_config
                event_binding['loop'] = True

            if archive_config is not None:
                topics_archive[topic] = archive_config
                event_binding['archive'] = True

        self.logger.debug(None, f"Loop topics: {topics_loop}.")
        self.logger.debug(None, f"Archive topics: {topics_archive}.")
        return topics_loop, topics_archive, event_binding.keys()

    def _configure_topic(self, service_dict, topic):
        """ Resolve one topic, returning its (loop, archive) configs, or (None, None) when unpublished. """
        topic_dict = service_dict['topics'].get(topic, {})
        field_options = self._resolve_field_options(service_dict, topic_dict)
        topic_options = self._resolve_topic_options(service_dict, topic_dict)

        fields = self._configure_topic_fields(field_options, topic_dict.get('fields', None))
        self._apply_field_list_overrides(topic_dict, fields)

        # ToDo: add a check that ignore_field and publish_field are mutually exclusive
        # ToDo: Could go as far making sure there are no fully configured fields...

        if not topic_options['publish']:
            return None, None

        loop_config = None
        archive_config = None
        if 'loop' in topic_options['binding']:
            self.logger.info(None, f"Publishing to {topic} for loop data.")
            loop_config = self._build_topic_config(topic_options, field_options, fields)

        if 'archive' in topic_options['binding']:
            self.logger.info(None, f"Publishing to {topic} for archive data.")
            archive_config = self._build_topic_config(topic_options, field_options, fields)

        return loop_config, archive_config

    @staticmethod
    def _resolve_field_options(service_dict, topic_dict):
        """ Resolve the field level options, applying the service level defaults. """
        return {
            # These are field level options that can have default options at the topic level
            'ignore': to_bool(topic_dict.get('ignore', False)),
            'publish_none_value': to_bool(topic_dict.get('publish_none_value', False)),
            # These are field level options that have default options above the topic level
            'append_unit_label': to_bool(topic_dict.get('append_unit_label', service_dict.get('append_unit_label', True))),
            'conversion_type': topic_dict.get('conversion_type', service_dict.get('conversion_type', 'string')),
            'round': to_int(topic_dict.get('round', service_dict.get('round', None))),
            'format_string': topic_dict.get('format_string', service_dict.get('format_string', None)),
        }

    @staticmethod
    def _resolve_topic_options(service_dict, topic_dict):
        """ Resolve the topic level options, applying the service level defaults. """
        minimum_interval = to_int(topic_dict.get('minimum_interval', service_dict.get('minimum_interval', 0)))
        return {
            'publish': to_bool(topic_dict.get('publish', True)),
            'binding': weeutil.weeutil.option_as_list(topic_dict.get('binding', ['archive', 'loop'])),
            'unit_system': weewx.units.unit_constants[topic_dict.get('unit_system',
                                                                     service_dict.get('unit_system', 'US'))],
            # These are topic level options that can have default options
            'qos': to_int(topic_dict.get('qos', service_dict.get('qos', 0))),
            'minimum_interval': minimum_interval * 60,
            'suppression_threshold': to_float(
                topic_dict.get('suppression_threshold', service_dict.get('suppression_threshold', 0))),
            'retain': to_bool(topic_dict.get('retain', service_dict.get('retain', False))),
            'type': topic_dict.get('type', service_dict.get('type', 'json')),
        }

    def _configure_topic_fields(self, field_options, fields_dict):
        """ Configure the topic fields. """
        if fields_dict is None:
            return {}
        return self.configure_fields(fields_dict, field_options)

    @staticmethod
    def _build_topic_config(topic_options, field_options, fields):
        """ Build the topic configuration. """
        return {
            'qos': topic_options['qos'],
            'minimum_interval': topic_options['minimum_interval'],
            'suppression_threshold': topic_options['suppression_threshold'],
            'retain': topic_options['retain'],
            'type': topic_options['type'],
            'unit_system': topic_options['unit_system'],
            'ignore': field_options['ignore'],
            'append_unit_label': field_options['append_unit_label'],
            'conversion_type': field_options['conversion_type'],
            'round': field_options['round'],
            'format_string': field_options['format_string'],
            'fields': dict(fields),
            'data_last_published': {},
        }

    @staticmethod
    def _apply_field_list_overrides(topic_dict, fields):
        """ Apply the deprecated ignore_fields and publish_fields options. """
        for ignore_field in to_list(topic_dict.get('ignore_fields', [])):
            fields[ignore_field] = {
                'ignore': True
            }

        for publish_field in to_list(topic_dict.get('publish_fields', [])):
            fields[publish_field] = {
                'ignore': False
            }

    def thread_start(self):
        """Start the publishing thread."""
        self.logger.info(None, "Starting up queue processor.")
        self._thread.start()

        if not self._thread.is_alive():
            raise weewx.WakeupError("Unable to start MQTT publishing thread.")

    def new_loop_packet(self, event):
        """ Handle loop packets. """
        self._handle_record('loop', copy.deepcopy(event.packet))

    def new_archive_record(self, event):
        """ Handle archive records. """
        self._handle_record('archive', copy.deepcopy(event.record))

    def _handle_record(self, data_type, data):
        """ Queue a record for publishing, restarting the thread if it has died. """
        self._check_queue_backlog()

        if not self._thread.is_alive():
            self._restart_thread(data_type, data)
            return

        self.data_queue.put({'time_stamp': data.get('dateTime', time.time()),
                             'type': data_type,
                             'data': data})
        self._log_input_queue_size()

        # A bit of a hack. The thread is running and the MQTT client is connected.
        # So, we will reset the restart count.
        if self._thread.processor.publisher and self._thread.processor.publisher.connected:
            self.thread_restarts = 0

    def _check_queue_backlog(self):
        """ Log an error when the input queue is filling up. """
        size = queue_size(self.data_queue)
        if size and size % 10 == 0:
            self.logger.error(None, f"Data queue has size of {size}.")

    def _restart_thread(self, data_type, data):
        """ Replace a dead publishing thread, or give up when the restart budget is spent. """
        if self.thread_restarts >= self.max_thread_restarts:
            raise weewx.StopNow("MQTT publishing thread has stopped.")

        self.thread_restarts += 1
        if self.multiprocess:
            self._thread = PublishWeeWXProcess(self.logger_queue, self.data_queue, self.processor_config)
        else:
            self._thread = PublishWeeWXThread(self.logger_queue, self.data_queue, self.processor_config)
        self._thread.daemon = True

        self.thread_start()

        # A time stamp is required here: the replacement thread has not seen this record yet.
        self.data_queue.put({'time_stamp': data['dateTime'], 'type': data_type, 'data': data})
        self._log_input_queue_size()

    def _log_input_queue_size(self):
        """ Log the input queue size under the queue monitor flag. """
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_config['monitor_queue'], None,
                                                             (f"monitor: Input queue size: "
                                                              f"{queue_size_text(queue_size(self.data_queue))}")))

    def shutDown(self):
        """Run when an engine shutdown is requested."""
        self.logger.info(None, "Shutting down.")
        self._shut_down_publishing()
        self._shut_down_logger()
        # Logged directly: queued entries are never written once the logger thread has stopped.
        log_direct(self.name, 'INFO', "MQTTPublish is shut down.")

    def _shut_down_publishing(self):
        """Stop the publishing thread, if one is running."""
        if not self._thread:
            return

        discarded = self._drain_data_queue()
        if discarded:
            self.logger.info(None, f"Discarded {discarded} queued item(s).")
        self.logger.info(None, "Shutting down the queue processor.")
        self.data_queue.put({'time_stamp': time.time(), 'type': 'shutdown', 'data': {}})

        self._wait_for_thread(self._thread)
        self._thread = None

    def _shut_down_logger(self):
        """Stop the thread that hands log records over to the WeeWX logger."""
        self.logger.info(None, "Shutting down the logger thread.")
        self.logger.shutdown(self.wait_for_thread_shutdown)
        if self.multiprocess:
            # Nothing drains this queue now, and the interpreter joins its feeder thread at
            # exit. Do not let that wait on a feeder that is stuck behind a worker which had
            # to be killed while it held the queue's write lock.
            self.logger_queue.cancel_join_thread()

    def _drain_data_queue(self):
        """Take items off the data queue until a get times out on an empty queue.

            Returns the number of items taken. """
        discarded = 0
        while self._drain_one_item():
            discarded += 1
        return discarded

    def _drain_one_item(self):
        """Take one item. Returns False once the queue is empty.

        Another process may already be performing the get operation and, without
        time to acquire the lock for exclusive access, Queue.Empty is raised even
        though the queue is not empty. So an Empty is only conclusive when the
        queue also reports itself empty.
        https://github.com/python/cpython/issues/87302#issuecomment-3659919391
        """
        try:
            self.data_queue.get(timeout=0.05)
        except Queue.Empty:
            return bool(queue_size(self.data_queue))
        return True

    def _wait_for_thread(self, thread):
        """Wait for a thread to stop, warning when it does not.

            The warning is logged directly, so it survives a logger thread that is stuck. """
        thread.join(self.wait_for_thread_shutdown)
        if thread.is_alive():
            log_direct(self.name, 'ERROR',
                       f"{thread.name} did not shut down within {self.wait_for_thread_shutdown} seconds.")


# The worker must be forked: it inherits the parent's logging streams (see
# PublishWeeWXProcess._start_processor) and the config objects it is handed are not
# picklable. 'fork' is not the default everywhere that matters — Python 3.14 makes
# 'forkserver' the default on Linux, and macOS has defaulted to 'spawn' since 3.8 —
# so use the fork context explicitly whenever the platform offers it.
if 'fork' in multiprocessing.get_all_start_methods():
    _ProcessBase = multiprocessing.get_context('fork').Process
    PROCESS_START_METHOD = 'fork'
else:
    _ProcessBase = multiprocessing.Process
    PROCESS_START_METHOD = multiprocessing.get_start_method()


class QueueProcessor(_ProcessBase):  # pylint: disable=too-many-instance-attributes
    """Publish WeeWX data to MQTT. """
    # For some reason, when PublishWeeWXProcess was a process, getting data from the Queue would lock.
    # The locks seemed to random. I tried all types of multiprocessing queues and Pipe (send/recv).
    # Changing PublishWeeWXProcess to a thread that re-queues the data for this process seems to have fixed it.
    # Note, PublishWeeWXThread calls this class's run method directly, avoiding the overhead of the extra queue.
    # The queueing problem was on Ubuntu 22.04 and python 3.10.13
    UNIT_REDUCTIONS = {
        'degree_F': 'F',
        'degree_C': 'C',
        'inch': 'in',
        'mile_per_hour': 'mph',
        'mile_per_hour2': 'mph',
        'km_per_hour': 'kph',
        'km_per_hour2': 'kph',
        'knot': 'knot',
        'knot2': 'knot2',
        'meter_per_second': 'mps',
        'meter_per_second2': 'mps',
        'degree_compass': None,
        'watt_per_meter_squared': 'Wpm2',
        'uv_index': None,
        'percent': None,
        'unix_epoch': None,
    }

    def __init__(self,
                 logger_queue,
                 data_queue,
                 processor_config):
        multiprocessing.Process.__init__(self)
        self.name = self.__class__.__name__

        self.logger_queue = logger_queue
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None, "Initializing queue processor."))

        self.start_time = 0

        self.monitor_config = processor_config['monitor_config']
        self.monitor_queue = self.monitor_config['monitor_queue']
        self.monitor_record_update = self.monitor_config['monitor_record_update']
        self.monitor_on_weewx_data = self.monitor_config['monitor_on_weewx_data']

        self.plugins = processor_config['plugins']
        self.weewx_dict = processor_config['weewx_dict']
        self.manager_dict = processor_config['manager_dict']
        self.publisher = None

        self.db_manager = None
        self.plugin_manager = None

        self.mqtt_config = processor_config['mqtt_config']
        self.topics_loop = processor_config['topics_loop']
        self.topics_archive = processor_config['topics_archive']
        self.all_topics = {**self.topics_loop, **self.topics_archive}
        self.lwt_dict = self.mqtt_config.get('lwt')

        self.data_queue = data_queue

        # Stops the thread when False.  ToDo: eliminate?
        self.process = True

    def profile(self, msg):
        """ Log the profiling data. """
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None, msg))

    def update_record(self, topic_dict, _time_stamp, record):
        """ Update the record. """
        final_record = {}
        interval_end = self._minimum_interval_end(topic_dict)
        updated_record = weewx.units.to_std_system(record, topic_dict['unit_system'])

        publish_interval_end_ts = False
        for field in updated_record:
            (new_interval, updates) = self._update_field(topic_dict, updated_record, field, interval_end)
            final_record.update(updates)
            publish_interval_end_ts = publish_interval_end_ts or new_interval

        if final_record and interval_end is not None and publish_interval_end_ts:
            final_record['interval_end_ts'] = interval_end

        return final_record

    @staticmethod
    def _minimum_interval_end(topic_dict):
        """ Get the end of the current minimum interval, if there is one. """
        if topic_dict['minimum_interval']:
            return startOfInterval(time.time(), topic_dict['minimum_interval']) + topic_dict['minimum_interval']
        return None

    def _update_field(self, topic_dict, updated_record, field, interval_end):
        """ Update one field of the record.

        Returns a (new_interval, updates) tuple, where updates holds the
        fields to publish and new_interval is True when the field advanced
        to a new minimum interval.
        """
        fieldinfo = topic_dict['fields'].get(field, {})
        if fieldinfo.get('ignore', topic_dict.get('ignore')):
            return False, {}

        value = updated_record[field]
        publish_none_value = fieldinfo.get('publish_none_value', topic_dict.get('publish_none_value'))
        if value is None and not publish_none_value:
            return False, {}

        (name, updated_value) = self.update_field(topic_dict,
                                                  fieldinfo,
                                                  field,
                                                  value,
                                                  updated_record['usUnits'])
        threshold = fieldinfo.get('suppression_threshold', topic_dict.get('suppression_threshold'))

        last_published = topic_dict['data_last_published'].get(name, {})
        last_published_timestamp = last_published.get('interval_end')

        new_interval = interval_end is None or last_published_timestamp is None or interval_end > last_published_timestamp

        updates = {}
        if self._should_publish_value(new_interval, updated_value, last_published.get('value'), threshold):
            updates[name] = self._format_value(topic_dict, fieldinfo, updated_value)
            topic_dict['data_last_published'][name] = {
                'value': updated_value,
                'interval_end': interval_end,
            }

        return new_interval, updates

    @staticmethod
    def _should_publish_value(new_interval, value, last_published_value, threshold):
        """ Decide whether the value should be published. """
        # Either value or last_published_value is None, but not both nor neither.
        is_none = (value is None) != (last_published_value is None)
        # A None value has no magnitude to compare against the suppression threshold.
        # So publish it when it appears or disappears, but not on every record.
        if new_interval or is_none:
            return True
        if value is None or last_published_value is None:
            return False
        return value < last_published_value - threshold or value > last_published_value + threshold

    @staticmethod
    def _format_value(topic_dict, fieldinfo, value):
        """ Format the value, if a format string is configured. """
        format_string = fieldinfo.get('format_string', topic_dict.get('format_string'))
        if format_string is not None and value is not None:
            return format_string % value
        return value

    @staticmethod
    def update_field(topic_dict, fieldinfo, field, value, unit_system):
        """ Update field. """
        name = fieldinfo.get('name', field)
        if fieldinfo.get('append_unit_label', topic_dict.get('append_unit_label')):
            name = QueueProcessor._append_unit_label(name, fieldinfo.get('unit'), unit_system)

        converted_value = QueueProcessor._convert_unit(fieldinfo, field, value, unit_system)

        conversion_type = fieldinfo.get('conversion_type', topic_dict.get('conversion_type'))
        round_amount = fieldinfo.get('round', topic_dict.get('round'))
        converted_value = QueueProcessor._coerce_value(converted_value, conversion_type, round_amount)

        return name, converted_value

    @staticmethod
    def _append_unit_label(name, unit, unit_system):
        """ Return the name with the field's unit label appended, when it has one. """
        if unit is None:
            (unit_type, _) = weewx.units.getStandardUnitType(unit_system, name)
        else:
            unit_type = unit
        unit_type = QueueProcessor.UNIT_REDUCTIONS.get(unit_type, unit_type)
        if unit_type is None:
            return name
        return f"{name}_{unit_type}"

    @staticmethod
    def _convert_unit(fieldinfo, field, value, unit_system):
        """ Convert the value to the configured unit, or pass it through untouched. """
        unit = fieldinfo.get('unit')
        if unit is None:
            return value
        (from_unit, from_group) = weewx.units.getStandardUnitType(unit_system, field)
        return weewx.units.convert((value, from_unit, from_group), unit)[0]

    @staticmethod
    def _coerce_value(value, conversion_type, round_amount):
        """ Apply the configured type conversion, then the configured rounding. """
        if conversion_type == 'integer':
            value = to_int(value)
        elif conversion_type == 'float':
            value = to_float(value)

        if round_amount and isinstance(value, float):
            value = round(value, round_amount)
        return value

    def publish_row(self, time_stamp, data, topics):
        """ Publish the data. """
        immediate_time = 0
        delay_time = 0
        process_time = time.time()
        for topic in topics:
            record = copy.deepcopy(data)
            run_time = 0
            for plugin_name in self.publisher.plugin_manager.callbacks['update_record']['immediate']:
                start_time = time.time()
                self.publisher.plugin_manager.callbacks['update_record']['immediate'][plugin_name](self.publisher.client,
                                                                                                   topic,
                                                                                                   record,
                                                                                                   data['usUnits'],
                                                                                                   topics[topic]['qos'],
                                                                                                   topics[topic]['retain'])
                delta_time = time.time() - start_time
                run_time += delta_time
                self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_record_update, None,
                                                                     (f"monitor: {delta_time:<12.10f} update_record (immediate) "
                                                                      f"{topic} for {plugin_name}")))

            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_record_update, None,
                                                                 (f"monitor: {run_time:<12.10f} update_record (immediate) {topic}")))
            immediate_time += run_time

            start_time = time.time()
            updated_record = self.update_record(topics[topic], time_stamp, record)
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_record_update, None,
                                                                 (f"monitor: {(time.time() - start_time):<12.10f} "
                                                                  f"update_record (update_record) {topic}")))

            run_time = 0
            for plugin_name in self.publisher.plugin_manager.callbacks['update_record']['delay']:
                # Note, this is called with the unit_system from the configuration because:
                # 1. The record has been converted to this unit_system
                # 2. The record may not be publishing the field usUnits.
                # self.profile(f"  profile: before delay update_record {time.time() - self.start_time} {topic} {plugin_name}")
                start_time = time.time()
                self.publisher.plugin_manager.callbacks['update_record']['delay'][plugin_name](self.publisher.client,
                                                                                               topic,
                                                                                               updated_record,
                                                                                               topics[topic]['unit_system'],
                                                                                               topics[topic]['qos'],
                                                                                               topics[topic]['retain'])
                delta_time = time.time() - start_time
                run_time += delta_time
                self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_record_update, None,
                                                                     (f"monitor: {delta_time:<12.10f} update_record (delay) "
                                                                      f"{topic} for {plugin_name}")))
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_record_update, None,
                                                                 (f"monitor: {run_time:<12.10f} update_record (delay) {topic}")))
            delay_time += run_time

            start_time = time.time()
            self.publish_record(time_stamp, topic, topics[topic], updated_record)
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_record_update, None,
                                                                 (f"monitor: {(time.time() - start_time):<12.10f} "
                                                                  f"update_record (publish_message) {topic} ")))

        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_record_update, None,
                                                             (f"monitor: {immediate_time:<12.10f} update_record (immediate)")))
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_record_update, None,
                                                             (f"monitor: {delay_time:<12.10f} update_record (delay)")))

        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_record_update, None,
                                                             (f"monitor: {(time.time() - process_time):<12.10f} "
                                                              f"update_record (publish_row total)")))

    def publish_record(self, time_stamp, topic, topic_dict, updated_record):
        """ Publish an updated record, using the topic's configured type. """
        if not updated_record:
            return

        if topic_dict['type'] == 'json':
            self.publisher.publish_message(time_stamp,
                                           topic_dict['qos'],
                                           topic_dict['retain'],
                                           topic,
                                           json.dumps(updated_record))
        if topic_dict['type'] == 'keyword':
            data_keyword = ', '.join(f"{key}={val}" for (key, val) in updated_record.items())
            self.publisher.publish_message(time_stamp,
                                           topic_dict['qos'],
                                           topic_dict['retain'],
                                           topic,
                                           data_keyword)
        if topic_dict['type'] == 'individual':
            for key, value in updated_record.items():
                self.publisher.publish_message(time_stamp,
                                               topic_dict['qos'],
                                               topic_dict['retain'],
                                               topic + '/' + key,
                                               value)

    def _reset_signal_handlers(self):
        """ Take the signal handlers this process inherited from WeeWX out of the picture.

            A fork inherits both handlers, and neither makes sense in this worker.

            A Ctrl-C reaches every process in the foreground process group. An interrupt
            while this worker holds a queue lock would leave the lock acquired, so let
            the service send the shutdown item instead.

            WeeWX installs a SIGTERM handler that raises Terminate. Inherited here, it
            turns Process.terminate() (which sends SIGTERM) into an exception in the
            worker instead of ending it, so a worker that missed its shutdown item keeps
            the interpreter alive at exit. Restore the default so terminate() ends it.

            The service also runs this class in a thread, where signal() is illegal and
            WeeWX has to keep handling both signals.
        """
        if multiprocessing.current_process() is self:
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            signal.signal(signal.SIGTERM, signal.SIG_DFL)

    def run(self):
        """ Process the queue. """
        self._reset_signal_handlers()
        threading.current_thread().name = f"MQTTPublish-{threading.get_native_id()}"

        try:
            self.create_plugins()

            # need to instantiate inside thread
            self.publisher = Publisher(self.logger_queue,
                                       self.plugin_manager,
                                       self, self.mqtt_config,
                                       self.monitor_config)

            with weewx.manager.open_manager(self.manager_dict) as db_manager:
                self.db_manager = db_manager
                self.process_queue()

            # MQTT's LWT is sent from the broker on an unexpected disconnect.
            # So we need to send an offline message on an 'expected' disconnect.
            self.publisher.publish_lwt_offline()

            # Give paho a bounded chance to confirm the in-flight messages before disconnecting.
            self.publisher.wait_for_inflight_messages(self.mqtt_config.get('wait_for_inflight', 0))

            self.publisher.client.disconnect()
        finally:
            # Stop paho's network loop thread. It must outlive the disconnect, so the DISCONNECT gets sent.
            # It is stopped before the plugins so no callback arrives after a plugin has closed its resources.
            if self.publisher is not None:
                self.publisher.client.loop_stop()
            if self.plugin_manager is not None:
                self.plugin_manager.shutdown()

        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None, "Queue processor is shut down."))

    def create_plugins(self):
        """ Create the plugin manager and instantiate each configured plugin. """
        self.plugin_manager = PluginManager(self.logger_queue,
                                            self.monitor_config,
                                            self.mqtt_config,
                                            self.all_topics,
                                            self.weewx_dict)
        for plugin in self.plugins:
            plugin_dict = self.plugins[plugin]
            if plugin_dict.get('module'):
                plugin_name = f"{plugin_dict['module']}.{plugin}"
            elif plugin_dict.get('plugin'):
                plugin_name = plugin_dict['plugin']
            else:
                # Match Configurator._validate_plugin: a bad section must not take the service down.
                self.logger_queue.put(mqttcommon.Logger.create_entry(
                    self.name, 'ERROR', None, f"{plugin} is missing the 'plugin' or 'module' option."))
                continue
            self.plugin_manager.create_plugin(plugin, plugin_name, plugin_dict)

    def process_queue(self):
        """ Pull items off the queue and process them until asked to shut down. """
        prev_time = time.time()
        while self.process:
            try:
                data2 = self.data_queue.get(block=True, timeout=self.mqtt_config['wait_for_queue_element'])
                prev_time = self.handle_queue_item(data2, prev_time)
                if prev_time is None:
                    break
            except Queue.Empty:
                self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_queue, None,
                                                                     (f"monitor: Queue is empty. "
                                                                      f"Waiting {self.mqtt_config['wait_for_queue_element']}")))

    def handle_queue_item(self, data2, prev_time):
        """ Process one queue item.

        Returns the new previous time, or None when the processor is shutting down.
        """
        data_type = data2['type']
        if data_type == 'shutdown':
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None, "Shutting down."))
            self.process = False
            return None

        size = queue_size(self.data_queue)
        data2['queue_size'] = size
        curr_time = time.time()
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_queue, None,
                                                             (f"monitor: Queue size: {queue_size_text(size)} "
                                                              f"Process time: {curr_time - prev_time}")))

        self.on_weewx_data_immediate(data2)

        time_stamp = data2['time_stamp']
        data = data2['data']
        if data_type == 'loop':
            self.publish_row(time_stamp, data, self.topics_loop)
        elif data_type == 'archive':
            self.publish_row(time_stamp, data, self.topics_archive)
        else:
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'ERROR', None, f"Unknown data type, {data_type}."))

        self.on_weewx_data_delay(data2)

        return curr_time

    def on_weewx_data_immediate(self, data2):
        """ Run the 'immediate' on_weewx_data plugin callbacks. """
        run_time = 0
        for plugin_name in self.plugin_manager.callbacks['on_weewx_data']['immediate']:
            start_time = time.time()
            self.plugin_manager.callbacks['on_weewx_data']['immediate'][plugin_name](data2)
            delta_time = time.time() - start_time
            run_time += delta_time
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_on_weewx_data, None,
                                                                 (f"monitor: {delta_time:<12.10f} on_weewx_data (immediate) "
                                                                  f"{plugin_name}")))
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_on_weewx_data, None,
                                                             (f"monitor: {run_time:<12.10f} on_weewx_data (immediate)")))

    def on_weewx_data_delay(self, data2):
        """ Run the 'delay' on_weewx_data plugin callbacks. """
        run_time = 0
        for plugin_name in self.plugin_manager.callbacks['on_weewx_data']['delay']:
            start_time = time.time()
            self.plugin_manager.callbacks['on_weewx_data']['delay'][plugin_name](data2)
            delta_time = time.time() - start_time
            run_time += delta_time
            self.logger_queue.put(mqttcommon.Logger.create_entry(
                self.name, self.monitor_on_weewx_data, None,
                f"monitor: {delta_time:<12.10f} on_weewx_data (delay) {plugin_name}"))
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_on_weewx_data, None,
                                                             (f"monitor: {run_time:<12.10f} on_weewx_data (delay) "
                                                              f"")))

class PublishWeeWXThread(threading.Thread):
    """Publish WeeWX data to MQTT. """
    def __init__(self,
                 logger_queue,
                 data_queue,
                 processor_config):
        threading.Thread.__init__(self)
        self.daemon = True
        self.name = self.__class__.__name__

        self.logger_queue = logger_queue
        self.processor = QueueProcessor(self.logger_queue,
                                        data_queue,
                                        processor_config)

    def run(self):
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None, f"Starting queue thread, {self.name}."))

        self.processor.run()
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None, f"{self.name} is shut down."))

class PublishWeeWXProcess(threading.Thread):
    """Publish WeeWX data to MQTT. """
    def __init__(self,
                 logger_queue,
                 data_queue,
                 processor_config):
        threading.Thread.__init__(self)
        self.daemon = True
        self.name = self.__class__.__name__

        self.logger_queue = logger_queue
        self.data_queue = data_queue
        self.monitor_config = processor_config['monitor_config']
        self.out_queue = multiprocessing.JoinableQueue()
        self.processor = QueueProcessor(self.logger_queue,
                                        self.out_queue,
                                        processor_config)
        # The worker is expendable. Do not let a wedged one keep the interpreter alive.
        self.processor.daemon = True
        self._start_processor()

    def _start_processor(self):
        """ Fork the worker with the logging streams quiet.

            A fork copies the logging handlers and their file streams, including each
            stream's internal lock. If another thread is writing a log record at that
            moment, the child inherits the lock held and never releases it, so the first
            log call made directly in the child blocks forever. WeeWX does that from
            inside the publisher ('Type beaufort has been deprecated...'), which stops
            the worker draining its queue for good.

            Handler.handle() takes the handler's lock around emit(), and emit() is the
            only place the stream is written, so while this thread holds that lock no
            other thread can be inside emit() and no stream lock can be held at the fork.
            A thread that wants to log waits on the handler lock until the fork is done.
        """
        handlers = self._logging_handlers()
        for handler in handlers:
            handler.acquire()
        try:
            self.processor.start()
        finally:
            for handler in handlers:
                handler.release()

    @staticmethod
    def _logging_handlers():
        """ Every handler attached to the root logger or to a named logger. """
        handlers = list(logging.getLogger().handlers)
        for logger in logging.root.manager.loggerDict.values():
            if isinstance(logger, logging.Logger):
                handlers.extend(logger.handlers)

        # A handler can be attached to more than one logger; lock it once.
        unique = []
        for handler in handlers:
            if not any(handler is seen for seen in unique):
                unique.append(handler)
        return unique

    def run(self):
        """ Feed the worker, and report a worker that has exited.

            A worker that dies is otherwise invisible: it takes nothing out of its queue, so
            the records pile up and publishing stops. Ending this thread instead is what the
            service reacts to: the next record starts publishing again, within the
            'max_thread_restarts' budget. """
        while True:
            data = self._next_record()
            if data is None:
                return

            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_config['monitor_queue'], None,
                                                                 (f"monitor: Input-2 queue size: "
                                                                  f"{queue_size_text(queue_size(self.data_queue))}")))
            self.out_queue.put(data)
            if data['type'] == 'shutdown':
                break
            self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, self.monitor_config['monitor_queue'], None,
                                                                 (f"monitor: Output queue size: "
                                                                  f"{queue_size_text(queue_size(self.out_queue))}")))

        # The processor was told to shut down; wait for it.
        if self.processor:
            self._stop_processor()
        self.logger_queue.put(mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                             "PublishWeeWXProcess is shut down."))

    def _next_record(self):
        """ The next record to feed, or None when the worker has exited.

            The worker is checked before every wait, so one that exits is noticed within
            'PROCESSOR_CHECK_INTERVAL' whether or not records are arriving. """
        while self.processor.is_alive():
            try:
                return self.data_queue.get(block=True, timeout=PROCESSOR_CHECK_INTERVAL)
            except Queue.Empty:
                pass

        self._log_processor_exit()
        return None

    def _log_processor_exit(self):
        """ Report a worker that exited, with the code it exited with.

            Logged directly: the thread is about to end and this entry must not be lost.
        """
        log_direct(self.name, 'ERROR',
                   f"The queue processor exited with code {exit_code_text(self.processor.exitcode)}.")

    def _stop_processor(self):
        """ Stop the worker process, escalating when it will not go.

            The interpreter joins every child process it knows about at exit, so a worker
            that survives here keeps WeeWX from exiting. It is first asked nicely, then
            terminated, then killed, and each step is bounded. The messages are logged
            directly, so a stuck logger thread cannot swallow them.
        """
        self.processor.join(PROCESSOR_SHUTDOWN_TIMEOUT)
        if not self.processor.is_alive():
            return

        log_direct(self.name, 'ERROR',
                   f"The queue processor did not shut down within {PROCESSOR_SHUTDOWN_TIMEOUT} seconds, "
                   "terminating it.")
        # The worker has the default SIGTERM handler, but it may be inside a C call
        # that does not return to Python, so follow up with an uncatchable signal.
        self.processor.terminate()
        self.processor.join(PROCESSOR_SIGNAL_TIMEOUT)
        if not self.processor.is_alive():
            return

        log_direct(self.name, 'ERROR', "The queue processor did not terminate, killing it.")
        self.processor.kill()
        self.processor.join(PROCESSOR_SIGNAL_TIMEOUT)
        if self.processor.is_alive():
            log_direct(self.name, 'ERROR', "Unable to kill the queue processor.")

def _default_config():
    """ A fresh example configuration, generated from the spec. """
    config_spec = configobj.ConfigObj(CONFIG_SPEC_TEXT.splitlines())
    config_spec.initial_comment = [
        '#',
        '# This is an example configuration for MQTTPublish',
        f'# It was created on {datetime.date.today()} at {datetime.datetime.now().strftime("%H:%M:%S")} with MQTTPublish version {VERSION}',
        '#',
        '',
        '# For additional information see, https://weewx-mqtt.github.io/publish/common-options',
    ]
    return config_spec


class Configurator(weewx_common.Configurator):
    """ Configure the MQTTPublish service. """

    description = '''
Run MQTTPublish in configure mode.
Configure mode provides utilities that make MQTTPublish easier to configure.
See https://weewx-mqtt.github.io/publish/configurator-mode/ for more information.
'''

    @classmethod
    def add_parsers(cls, parser, subcommand='configure'):  # pylint: disable=arguments-differ
        command_parser = parser.add_parser(subcommand,
                                           description=cls.description,
                                           formatter_class=argparse.RawDescriptionHelpFormatter)
        command_parser.add_argument('--create-example', help="Create an example MQTTPublish configuration.")
        cls.add_common_options(command_parser, conf_option='--config', conf_required=False, enable_option=True)
        return command_parser

    def __init__(self, parser, options, **kwargs):
        if self._needs_config(options) and not getattr(options, 'conf', None):
            parser.error("'--config' is required for this action.")
        configuration = MQTTPublishConfiguration()
        kwargs['section'] = MQTTPublishConfiguration.root_section
        kwargs['config_spec'] = configuration.config_spec
        kwargs['default_config'] = _default_config()
        kwargs['validate_section'] = self._validate_section
        super().__init__(parser, options, **kwargs)

    @staticmethod
    def _needs_config(options):
        """ The actions that edit or validate the stanza need the input file. """
        return not (getattr(options, 'create_example', None) or getattr(options, 'print_configspec', None))

    def _validate_section(self, section, config, *, error_msgs, warn_msgs):
        """ Validate the MQTTPublish section and the plugins it lists. """
        configuration = MQTTPublishConfiguration()
        configuration.validate(section,
                               "",
                               config,
                               section_configspec=configuration.config_spec[MQTTPublishConfiguration.root_section],
                               section_deprecated_options=MQTTPublishConfiguration.deprecated_options,
                               error_msgs=error_msgs,
                               warn_msgs=warn_msgs)
        try:
            _validate_username_only_authentication(config)
        except ValueError as exception:
            error_msgs.append(str(exception))

        # A --top-level input is only the stanza, so the plugin sections are not available.
        # The hook is handed the stanza body; the full file the configurator loaded carries the
        # top-level plugin sections.
        if not getattr(self.options, 'top_level', False):
            self._validate_plugins(self.config_dict, error_msgs, warn_msgs)

    @staticmethod
    def _validate_plugins(config, error_msgs, warn_msgs):
        """ Validate each plugin named by the MQTTPublish section. """
        plugins = config[MQTTPublishConfiguration.root_section].get('plugins', [])
        if isinstance(plugins, dict):
            error_msgs.append("'[[plugins]]' is deprecated, "
                              "see https://weewx-mqtt.github.io/publish/plugins/.")
            return

        for plugin in to_list(plugins):
            Configurator._validate_plugin(config, plugin, error_msgs, warn_msgs)

    @staticmethod
    def _validate_plugin(config, plugin, error_msgs, warn_msgs):
        """ Validate one plugin's section, using its validator when it has one. """
        if plugin not in config:
            error_msgs.append(f"{plugin} is missing its configuration section.")
            return

        plugin_section = config[plugin]
        # The runtime honors the deprecated 'module' form first; resolve the name the same way.
        if plugin_section.get('module'):
            plugin_name = f"{plugin_section['module']}.{plugin}"
        elif plugin_section.get('plugin'):
            plugin_name = plugin_section['plugin']
        else:
            error_msgs.append(f"{plugin} is missing the 'plugin' or 'module' option.")
            return

        try:
            plugin_class = weeutil.weeutil.get_object(plugin_name)
        except (AttributeError, ImportError, ValueError) as exception:
            error_msgs.append(f"Unable to load the plugin '{plugin_name}': {exception}.")
            return

        # A third-party plugin without a validator is only checked for the presence of its section.
        configuration = getattr(plugin_class, 'configuration', None)
        if configuration is None:
            return

        configuration = configuration()
        configuration.validate(plugin,
                               "",
                               plugin_section,
                               section_configspec=configuration.config_spec[configuration.root_section],
                               section_deprecated_options=configuration.deprecated_options,
                               error_msgs=error_msgs,
                               warn_msgs=warn_msgs)


def _add_simulate_parser(subparsers):
    """ The simulate command, the standalone loop-packet injector. """
    parser = subparsers.add_parser(
        'simulate',
        description="Send test loop packets through MQTTPublish without a live WeeWX.")
    parser.add_argument('--messages', required=True, dest='message_file',
                        help="The file with the test messages.")
    parser.add_argument('--max-loops', type=int, default=5,
                        help="The maximum number of 'wait loops' for the thread processing to terminate.")
    parser.add_argument('config_file')
    return parser


def build_parser():
    """ The command line parser. """
    parser = argparse.ArgumentParser(prog='mqttpublish',
                                     description="Operate the MQTTPublish service.")
    parser.add_argument('--version', action='version', version=f'%(prog)s {VERSION}')

    subparsers = parser.add_subparsers(dest='command', required=True, title='commands')
    Configurator.add_parsers(subparsers)
    _add_simulate_parser(subparsers)
    return parser


def _run_simulate(options):
    """ Dispatch loop packets from a file through a standalone service. """
    config_path = os.path.abspath(options.config_file)
    config = configobj.ConfigObj(config_path, file_error=True)

    min_config_dict = {
        'Station': {
            'altitude': [0, 'foot'],
            'latitude': 0,
            'station_type': 'Simulator',
            'longitude': 0
        },
        'Simulator': {
            'driver': 'weewx.drivers.simulator',
        },
        'Engine': {
            'Services': {}
        }
    }
    engine = weewx.engine.StdEngine(min_config_dict)

    setup_logging(True, config)
    mqtt_publish = MQTTPublish(engine, config)

    with open(options.message_file, encoding='UTF-8') as file_object:
        packets = json.load(file_object)

    for packet in packets:
        for key in packet.keys():
            obs = packet[key]
            if isinstance(obs, str) and obs.lower() == 'none':
                packet[key] = None
        new_loop_packet_event = weewx.Event(weewx.NEW_LOOP_PACKET, packet=packet)
        engine.dispatchEvent(new_loop_packet_event)

    loop_count = 0
    while loop_count < options.max_loops:
        print("sleeping")
        time.sleep(1)
        loop_count += 1

    mqtt_publish.shutDown()
    return 0


def run(options, out=None, err=None):
    """ Run a command, returning the exit code. """
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    if options.command == 'configure':
        return Configurator(build_parser(), options).run(out=out, err=err)
    return _run_simulate(options)


def main(argv=None):
    """ The command line entry point. """
    return run(build_parser().parse_args(argv))


if __name__ == '__main__':
    sys.exit(main())
