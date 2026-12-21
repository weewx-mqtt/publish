#    Copyright (c) 2025-2026 Rich Bell <bellrichm@gmail.com>
#
#    See the file LICENSE.txt for your full rights.
#

# pylint: disable=wrong-import-order
# pylint: disable=missing-module-docstring, missing-class-docstring, missing-function-docstring
# pylint: disable=invalid-name

import configobj
import contextlib
import queue as Queue
import time

import unittest
import mock

import weewx

import helpers
import user.mqttpublish

@contextlib.contextmanager
def configured_service():
    """ A disabled service with its thread and logger patched; yields (service, engine). """
    engine = mock.Mock()
    config = configobj.ConfigObj({'MQTTPublish': {'enable': False}})
    with mock.patch('user.mqttpublish.PublishWeeWXThread'):
        with mock.patch('user.mqttcommon.Logger'):
            yield user.mqttpublish.MQTTPublish(engine, config), engine


def expected_topic_defaults(**overrides):
    """ The default configured topic, with per-test overrides. """
    defaults = {
        'qos': 0,
        'minimum_interval': 0,
        'suppression_threshold': 0.0,
        'retain': False,
        'type': 'json',
        'unit_system': 1,
        'ignore': False,
        'append_unit_label': True,
        'conversion_type': 'string',
        'round': None,
        'format_string': None,
        'fields': {},
        'data_last_published': {},
    }
    defaults.update(overrides)
    return defaults


class TestMQTTConnectionOptions(unittest.TestCase):
    def test_defaults(self):
        options = user.mqttpublish.mqtt_connection_options({})

        self.assertEqual(options['host'], 'localhost')
        self.assertEqual(options['port'], 1883)
        self.assertEqual(options['keepalive'], 60)
        self.assertEqual(options['protocol'], user.mqttpublish.mqtt.MQTTv311)
        self.assertTrue(options['clientid'].startswith('MQTTPublish-'))
        self.assertIsNone(options['username'])
        self.assertIsNone(options['password'])
        self.assertFalse(options['send_username_without_password'])
        self.assertIsNone(options['tls'])
        self.assertEqual(options['min_delay'], 1)
        self.assertEqual(options['max_delay'], 120)

    def test_values(self):
        options = user.mqttpublish.mqtt_connection_options({
            'host': 'broker',
            'port': 1884,
            'keepalive': 30,
            'username': 'user',
            'password': 'secret',
            'clientid': 'configured',
            'protocol': 'MQTTv5',
            'tls': {'ca_certs': 'ca.pem'},
            'min_delay': 2,
            'max_delay': 60,
        }, default_clientid='tool')

        self.assertEqual(options['host'], 'broker')
        self.assertEqual(options['port'], 1884)
        self.assertEqual(options['keepalive'], 30)
        self.assertEqual(options['protocol'], user.mqttpublish.mqtt.MQTTv5)
        self.assertEqual(options['clientid'], 'configured')
        self.assertEqual(options['username'], 'user')
        self.assertEqual(options['password'], 'secret')
        self.assertEqual(options['tls'], {'ca_certs': 'ca.pem'})
        self.assertEqual(options['min_delay'], 2)
        self.assertEqual(options['max_delay'], 60)

    def test_blank_credentials_are_unset(self):
        # ConfigObj parses a shipped blank option as an empty string, not None.
        options = user.mqttpublish.mqtt_connection_options({'username': '', 'password': ''})

        self.assertIsNone(options['username'])
        self.assertIsNone(options['password'])

    def test_a_blank_shipped_password_leaves_a_configured_username_anonymous(self):
        options = user.mqttpublish.mqtt_connection_options({'username': 'user', 'password': ''})

        self.assertEqual(options['username'], 'user')
        self.assertIsNone(options['password'])

    def test_username_only_with_missing_password(self):
        options = user.mqttpublish.mqtt_connection_options({
            'username': 'api-key',
            'send_username_without_password': 'true',
        })

        self.assertEqual(options['username'], 'api-key')
        self.assertIsNone(options['password'])
        self.assertTrue(options['send_username_without_password'])

    def test_username_only_with_empty_password(self):
        options = user.mqttpublish.mqtt_connection_options({
            'username': 'api-key',
            'password': '',
            'send_username_without_password': 'true',
        })

        self.assertEqual(options['username'], 'api-key')
        self.assertIsNone(options['password'])
        self.assertTrue(options['send_username_without_password'])

    def test_username_only_requires_a_nonempty_username(self):
        with self.assertRaisesRegex(ValueError, 'requires a non-empty username'):
            user.mqttpublish.mqtt_connection_options({'send_username_without_password': 'true'})

    def test_username_only_rejects_a_password_without_leaking_it(self):
        with self.assertRaisesRegex(ValueError, 'cannot use a password') as error:
            user.mqttpublish.mqtt_connection_options({
                'username': 'api-key',
                'password': 'secret',
                'send_username_without_password': 'true',
            })

        self.assertNotIn('secret', str(error.exception))

    def test_username_only_rejects_an_invalid_flag(self):
        with self.assertRaisesRegex(ValueError, "Invalid 'send_username_without_password' option"):
            user.mqttpublish.mqtt_connection_options({'send_username_without_password': 'maybe'})

    def test_default_clientid(self):
        options = user.mqttpublish.mqtt_connection_options({}, default_clientid='tool')

        self.assertEqual(options['clientid'], 'tool')


class TestQueueSize(unittest.TestCase):
    def test_reports_the_number_queued(self):
        data_queue = Queue.Queue()
        self.assertEqual(user.mqttpublish.queue_size(data_queue), 0)

        data_queue.put(1)
        self.assertEqual(user.mqttpublish.queue_size(data_queue), 1)

    def test_a_platform_without_a_size_is_unknown(self):
        # multiprocessing.Queue.qsize() raises NotImplementedError on macOS.
        unsupported = mock.Mock()
        unsupported.qsize.side_effect = NotImplementedError

        self.assertIsNone(user.mqttpublish.queue_size(unsupported))

    def test_text_of_an_unknown_size(self):
        self.assertEqual(user.mqttpublish.queue_size_text(None), 'unknown')
        self.assertEqual(user.mqttpublish.queue_size_text(12), '12')


class TestInit(unittest.TestCase):
    def test_log_mqtt_option(self):
        mock_engine = mock.Mock()
        config_dict = {
            'MQTTPublish': {
                'log_mqtt': True,
                'topics': {},
            }
        }
        config = configobj.ConfigObj(config_dict)

        with mock.patch('user.mqttpublish.weewx.manager'):
            with mock.patch('user.mqttpublish.PublishWeeWXThread'):
                with mock.patch('user.mqttcommon.Logger'):
                    SUT = user.mqttpublish.MQTTPublish(mock_engine, config)

        self.assertTrue(SUT.mqtt_config['log_mqtt'])

    @staticmethod
    def _build_service(config_dict):
        """ Construct an enabled MQTTPublish service with its collaborators mocked. """
        engine = mock.Mock()
        config = configobj.ConfigObj(config_dict)

        with mock.patch('user.mqttpublish.weewx.manager'):
            with mock.patch('user.mqttpublish.PublishWeeWXThread'):
                with mock.patch('user.mqttpublish.PublishWeeWXProcess') as mock_process:
                    with mock.patch('user.mqttcommon.Logger') as mock_logger:
                        SUT = user.mqttpublish.MQTTPublish(engine, config)

        return SUT, engine, mock_logger.return_value, mock_process

    def test_deprecated_binding_option(self):
        _SUT, _, mock_logger, _ = self._build_service({
            'MQTTPublish': {
                'binding': 'archive',
                'topics': {},
            }
        })

        mock_logger.info.assert_any_call(None, "'binding' is deprecated, it is no longer used.")

    def test_multiprocess_uses_process_thread(self):
        SUT, _, _, mock_process = self._build_service({
            'MQTTPublish': {
                'multiprocess': True,
                'topics': {},
            }
        })

        mock_process.assert_called_once()
        # pylint: disable=protected-access
        self.assertIs(SUT._thread, mock_process.return_value)

    def test_binds_archive_and_loop_events(self):
        _, engine, _, _ = self._build_service({
            'MQTTPublish': {
                'topics': {
                    helpers.random_string(): {},
                },
            }
        })

        bindings = [call[0][0] for call in engine.bind.call_args_list]
        self.assertIn(weewx.NEW_ARCHIVE_RECORD, bindings)
        self.assertIn(weewx.NEW_LOOP_PACKET, bindings)

    def test_report_defaults_are_merged(self):
        SUT, _, _, _ = self._build_service({
            'MQTTPublish': {
                'topics': {},
            },
            'StdReport': {
                'Defaults': {
                    'Station': {
                        'altitude': '111, foot',
                    },
                },
            },
        })

        self.assertEqual(SUT.weewx_dict['defaults']['Station']['altitude'], '111, foot')

    def test_an_error_is_only_logged_by_default(self):
        _SUT, _, mock_logger, _ = self._build_service({
            'MQTTPublish': {
                'nosuchoption': '1',
                'topics': {},
            }
        })

        mock_logger.error.assert_any_call(None, 'Unknown option, MQTTPublish-nosuchoption.')

    def test_an_error_stops_startup_when_stop_is_true(self):
        with self.assertRaises(ValueError) as context:
            self._build_service({
                'MQTTPublish': {
                    'stop_on_validation_errors': 'true',
                    'nosuchoption': '1',
                    'topics': {},
                }
            })

        self.assertEqual(str(context.exception), 'Unknown option, MQTTPublish-nosuchoption.')

    def test_a_disabled_service_is_not_validated(self):
        # The installer template ships a disabled service with a REPLACE_ME topic, which the
        # validator would otherwise reject and stop WeeWX from starting.
        with mock.patch('user.mqttcommon.Logger') as mock_logger:
            user.mqttpublish.MQTTPublish(mock.Mock(), configobj.ConfigObj({
                'MQTTPublish': {
                    'enable': 'false',
                    'topics': {'REPLACE_ME': {}},
                },
            }))

        mock_logger.return_value.error.assert_not_called()

    def test_username_only_authentication_redacts_username_in_logs(self):
        SUT, _, mock_logger, _ = self._build_service({
            'MQTTPublish': {
                'username': 'secret-username',
                'password': '',
                'send_username_without_password': 'true',
                'topics': {},
            }
        })

        self.assertIsNone(SUT.mqtt_config['password'])
        logged = repr(mock_logger.debug.call_args_list + mock_logger.info.call_args_list)
        self.assertNotIn('secret-username', logged)
        mock_logger.info.assert_any_call(
            None, 'MQTT authentication: username without a password (username hidden).')

    def test_legacy_authentication_keeps_username_in_configuration_logs(self):
        _, _, mock_logger, _ = self._build_service({
            'MQTTPublish': {
                'username': 'legacy-user',
                'password': 'legacy-password',
                'topics': {},
            }
        })

        self.assertIn('legacy-user', repr(mock_logger.debug.call_args_list))

    def test_invalid_username_only_authentication_stops_startup(self):
        with mock.patch('user.mqttcommon.Logger') as mock_logger:
            with mock.patch('user.mqttpublish.PublishWeeWXThread') as mock_thread:
                with self.assertRaisesRegex(ValueError, 'cannot use a password'):
                    user.mqttpublish.MQTTPublish(mock.Mock(), configobj.ConfigObj({
                        'MQTTPublish': {
                            'stop_on_validation_errors': 'false',
                            'username': 'api-key',
                            'password': 'secret',
                            'send_username_without_password': 'true',
                        },
                    }))

        mock_logger.assert_not_called()
        mock_thread.assert_not_called()

class TestConfigurationValidation(unittest.TestCase):
    @staticmethod
    def _validate(section):
        """ Run the structural validator over an MQTTPublish section. """
        configuration = user.mqttpublish.MQTTPublishConfiguration()
        error_msgs = []
        warn_msgs = []
        configuration.validate('MQTTPublish',
                               "",
                               section,
                               section_configspec=configuration.config_spec['MQTTPublish'],
                               section_deprecated_options=user.mqttpublish.MQTTPublishConfiguration.deprecated_options,
                               error_msgs=error_msgs,
                               warn_msgs=warn_msgs)
        return error_msgs, warn_msgs

    def test_a_valid_configuration_has_no_messages(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'enable': 'true',
            'stop_on_validation_errors': 'false',
            'qos': '1',
            'tls': {'enable': 'false'},
            'availability_topic': {'topic': 'status'},
            'topics': {
                'weather': {
                    'publish': 'true',
                    'binding': 'loop',
                    'fields': {
                        'outTemp': {
                            'name': 'outTemp',
                            'ignore': 'false',
                        },
                    },
                },
            },
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, [])

    def test_unknown_top_level_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({'nosuchoption': '1'}))

        self.assertEqual(error_msgs, ['Unknown option, MQTTPublish-nosuchoption.'])

    def test_unknown_topic_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'topics': {'weather': {'bogus': '2'}},
        }))

        self.assertEqual(error_msgs, ['Unknown option, MQTTPublish-topics-weather-bogus.'])

    def test_unknown_field_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'topics': {'weather': {'fields': {'outTemp': {'nonsense': '3'}}}},
        }))

        self.assertEqual(error_msgs, ['Unknown option, MQTTPublish-topics-weather-fields-outTemp-nonsense.'])

    def test_the_placeholder_topic_is_required(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'topics': {'REPLACE_ME': {}},
        }))

        self.assertEqual(error_msgs, ['A value is required for MQTTPublish-topics-REPLACE_ME.'])

    def test_deprecated_lwt_is_an_error(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({'lwt': {'topic': 'status'}}))

        self.assertEqual(error_msgs, ["'[[lwt]]' is deprecated, use '[[availability_topic]]'."])

    def test_deprecated_publishweewx_is_an_error(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({'PublishWeeWX': {'host': 'localhost'}}))

        self.assertEqual(error_msgs,
                         ["'PublishWeeWX' is deprecated, move its options to the top level '[MQTTPublish]'."])

    def test_deprecated_aggregates_is_an_error(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'topics': {'weather': {'aggregates': 'avg'}},
        }))

        self.assertEqual(error_msgs, ["'[aggregates]' is deprecated, it has moved to a plugin, "
                                      "see https://weewx-mqtt.github.io/publish/plugins/aggregatevalues/."])

    def test_deprecated_binding_is_a_warning(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({'binding': 'archive'}))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, ["'binding' is deprecated, it is no longer used."])

    def test_deprecated_retry_options_are_warnings(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'max_retries': '1',
            'wait_between_retries': '1',
            'wait_for_connection': '1',
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, ["'max_retries' is deprecated, it is no longer used.",
                                     "'wait_between_retries' is deprecated, it is no longer used.",
                                     "'wait_for_connection' is deprecated, it is no longer used."])

    def test_plugins_section_is_carved_out(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'plugins': {'PluginA': {'key': 'value'}},
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, [])

class TestPluginConfigurationContract(unittest.TestCase):
    def test_a_plugin_without_a_validator_gets_presence_only_checks(self):
        self.assertIsNone(user.mqttpublish.MQTTPlugin.configuration)

class TestConfigurePlugins(unittest.TestCase):
    @staticmethod
    def _build_service(config_dict):
        """ Construct an MQTTPublish service and return it with its mock logger. """
        with mock.patch('user.mqttcommon.Logger') as mock_logger:
            SUT = user.mqttpublish.MQTTPublish(mock.Mock(), configobj.ConfigObj(config_dict))

        return SUT, mock_logger.return_value

    def test_plugins_stanza_is_deprecated(self):
        SUT, mock_logger = self._build_service({
            'MQTTPublish': {
                'enable': False,
                'plugins': {
                    'PluginA': {'key': 'value'},
                },
            },
        })

        mock_logger.error.assert_any_call(
            None,
            "'[[plugins]]' is deprecated, see https://weewx-mqtt.github.io/publish/plugins/.")
        self.assertIn('PluginA', SUT.plugins)

    def test_plugins_list_reports_missing_configuration(self):
        SUT, mock_logger = self._build_service({
            'MQTTPublish': {
                'enable': False,
                'plugins': ['PluginA', 'PluginB'],
            },
            'PluginA': {'key': 'value'},
        })

        self.assertIn('PluginA', SUT.plugins)
        self.assertNotIn('PluginB', SUT.plugins)
        mock_logger.error.assert_any_call(None, 'PluginB is missing its configuration section.')

class TestConfigureTopics(unittest.TestCase):
    def test_config_topics(self):

        topic1 = helpers.random_string()
        service_dict = {
            'topics': {
                topic1: {},
            },
        }
        service_config = configobj.ConfigObj(service_dict)

        with configured_service() as (SUT, _):
            topics_loop, topics_archive, _ = SUT.configure_topics(service_config)
            expected_topics = {topic1: expected_topic_defaults()}
            self.assertDictEqual(topics_loop, expected_topics)
            self.assertDictEqual(topics_archive, expected_topics)

    def test_config_topics_with_fields(self):

        topic1 = helpers.random_string()
        field1 = helpers.random_string()
        service_dict = {
            'topics': {
                topic1: {
                    'fields': {
                        field1: {},
                    },
                },
            },
        }
        service_config = configobj.ConfigObj(service_dict)

        with configured_service() as (SUT, _):
            topics_loop, topics_archive, _ = SUT.configure_topics(service_config)
            expected_topics = {topic1: expected_topic_defaults(fields={
                field1: {
                    'name': field1,
                    'unit': None,
                    'ignore': False,
                    'publish_none_value': False,
                    'append_unit_label': True,
                    'conversion_type': 'string',
                    'round': None,
                    'format_string': None
                }
            })}
            self.assertDictEqual(topics_loop, expected_topics)
            self.assertDictEqual(topics_archive, expected_topics)

    def test_config_topics_with_field_defaults(self):

        topic1 = helpers.random_string()
        field1 = helpers.random_string()
        field2 = helpers.random_string()
        service_dict = {
            'topics': {
                topic1: {
                    'ignore': True,
                    'publish_none_value': True,
                    'append_unit_label': False,
                    'conversion_type': 'float',
                    'round': 2,
                    'format_string': '%s',
                    'fields': {
                        field1: {
                            'ignore': False,
                        },
                        field2: {
                            'round': 0,
                        },
                    },
                },
            },
        }
        service_config = configobj.ConfigObj(service_dict)

        with configured_service() as (SUT, _):
            topics_loop, topics_archive, _ = SUT.configure_topics(service_config)
            expected_fields = {
                field1: {
                    'name': field1,
                    'unit': None,
                    'ignore': False,
                    'publish_none_value': True,
                    'append_unit_label': False,
                    'conversion_type': 'float',
                    'round': 2,
                    'format_string': '%s'
                },
                field2: {
                    'name': field2,
                    'unit': None,
                    'ignore': True,
                    'publish_none_value': True,
                    'append_unit_label': False,
                    'conversion_type': 'float',
                    'round': 0,
                    'format_string': '%s'
                }
            }
            self.assertDictEqual(topics_loop[topic1]['fields'], expected_fields)
            self.assertDictEqual(topics_archive[topic1]['fields'], expected_fields)

    def test_config_topics_requires_topics_stanza(self):

        service_config = configobj.ConfigObj({})

        with configured_service() as (SUT, _):
            with self.assertRaises(ValueError) as context:
                SUT.configure_topics(service_config)

        self.assertEqual(str(context.exception), "[[topics]] is required.")

    def test_config_topics_not_published(self):

        topic1 = helpers.random_string()
        service_dict = {
            'topics': {
                topic1: {
                    'publish': False,
                },
            },
        }
        service_config = configobj.ConfigObj(service_dict)

        with configured_service() as (SUT, _):
            topics_loop, topics_archive, binding = SUT.configure_topics(service_config)

        self.assertDictEqual(topics_loop, {})
        self.assertDictEqual(topics_archive, {})
        self.assertEqual(list(binding), [])

    def test_config_topics_binding_excludes_archive(self):

        topic1 = helpers.random_string()
        service_dict = {
            'topics': {
                topic1: {
                    'binding': 'loop',
                },
            },
        }
        service_config = configobj.ConfigObj(service_dict)

        with configured_service() as (SUT, _):
            topics_loop, topics_archive, binding = SUT.configure_topics(service_config)

        self.assertIn(topic1, topics_loop)
        self.assertNotIn(topic1, topics_archive)
        self.assertEqual(list(binding), ['loop'])

    def test_config_topics_binding_excludes_loop(self):

        topic1 = helpers.random_string()
        service_dict = {
            'topics': {
                topic1: {
                    'binding': 'archive',
                },
            },
        }
        service_config = configobj.ConfigObj(service_dict)

        with configured_service() as (SUT, _):
            topics_loop, topics_archive, binding = SUT.configure_topics(service_config)

        self.assertNotIn(topic1, topics_loop)
        self.assertIn(topic1, topics_archive)
        self.assertEqual(list(binding), ['archive'])

    def test_config_topics_with_field_list_overrides(self):

        topic1 = helpers.random_string()
        ignore_field = helpers.random_string()
        publish_field = helpers.random_string()
        service_dict = {
            'topics': {
                topic1: {
                    'ignore_fields': ignore_field,
                    'publish_fields': publish_field,
                },
            },
        }
        service_config = configobj.ConfigObj(service_dict)

        with configured_service() as (SUT, _):
            topics_loop, _, _ = SUT.configure_topics(service_config)

        expected_fields = {
            ignore_field: {'ignore': True},
            publish_field: {'ignore': False},
        }
        self.assertDictEqual(topics_loop[topic1]['fields'], expected_fields)

class ServiceBase(unittest.TestCase):
    """ Common fixture: an enabled MQTTPublish service with its collaborators mocked. """
    # Subclasses exercise protected members, hence the blanket disable.
    # pylint: disable=protected-access

    @contextlib.contextmanager
    def _service(self, **kwargs):
        """ Yield the service, the thread/process/logger mocks, and the logger. """
        engine = mock.Mock()
        config = configobj.ConfigObj(self._service_config(**kwargs))
        # Entry construction stays real, so queue contents can be asserted on.
        real_create_entry = user.mqttcommon.Logger.create_entry

        with mock.patch('user.mqttpublish.weewx.manager'):
            with mock.patch('user.mqttpublish.PublishWeeWXThread') as mock_thread:
                with mock.patch('user.mqttpublish.PublishWeeWXProcess') as mock_process:
                    with mock.patch('user.mqttcommon.Logger') as mock_logger:
                        mock_logger.create_entry.side_effect = real_create_entry
                        SUT = user.mqttpublish.MQTTPublish(engine, config)
                        yield SUT, mock_thread, mock_process, mock_logger.return_value

    @staticmethod
    def _service_config(**kwargs):
        service_dict = {'topics': {}}
        service_dict.update(kwargs)
        return {'MQTTPublish': service_dict}

    @staticmethod
    def _kill_thread(SUT, replacement):
        """ Report the current publishing thread as dead; the next start yields replacement. """
        SUT._thread.is_alive.return_value = False
        replacement.is_alive.return_value = True
        return replacement

class TestHandleRecord(ServiceBase):
    # pylint: disable=protected-access
    # The patches have to stay in force while the service is exercised. Exiting
    # mock.patch restores the real PublishWeeWXThread, and the restart branch would
    # then build - and start - a genuine thread.

    def test_alive_thread_queues_record_and_logs_queue_size(self):
        with self._service(monitor_queue='MONITOR') as (SUT, _, _, _):
            data = {'dateTime': 1234567890, 'outTemp': 70.0}
            SUT._handle_record('loop', data)

            self.assertEqual(SUT.data_queue.qsize(), 1)
            item = SUT.data_queue.get_nowait()
            self.assertEqual(item, {'time_stamp': 1234567890, 'type': 'loop', 'data': data})
            log_item = SUT.logger_queue.get_nowait()
            self.assertEqual(log_item['log_type'], 'MONITOR')
            self.assertIn("Input queue size: 1", log_item['msg_text'])
            # A live thread is not restarted.
            self.assertEqual(SUT.thread_restarts, 0)

    def test_alive_thread_record_without_dateTime_stamps_itself(self):
        with self._service() as (SUT, _, _, _):
            before = time.time()
            SUT._handle_record('archive', {'outTemp': 70.0})
            after = time.time()

            item = SUT.data_queue.get_nowait()
            self.assertGreaterEqual(item['time_stamp'], before)
            self.assertLessEqual(item['time_stamp'], after)

    def test_connected_publisher_resets_restart_count(self):
        with self._service() as (SUT, _, _, _):
            SUT.thread_restarts = 2
            SUT._thread.processor.publisher.connected = True

            SUT._handle_record('loop', {'dateTime': 1234567890})

            self.assertEqual(SUT.thread_restarts, 0)

    def test_unconnected_publisher_keeps_restart_count(self):
        with self._service() as (SUT, _, _, _):
            SUT.thread_restarts = 2
            SUT._thread.processor.publisher.connected = False

            SUT._handle_record('loop', {'dateTime': 1234567890})

            self.assertEqual(SUT.thread_restarts, 2)

    def test_absent_publisher_keeps_restart_count(self):
        with self._service() as (SUT, _, _, _):
            SUT.thread_restarts = 2
            SUT._thread.processor.publisher = None

            SUT._handle_record('loop', {'dateTime': 1234567890})

            self.assertEqual(SUT.thread_restarts, 2)

    def test_dead_thread_is_restarted_and_record_queued(self):
        with self._service(monitor_queue='MONITOR') as (SUT, mock_thread, _, _):
            dead_thread = SUT._thread
            replacement = self._kill_thread(SUT, mock.Mock())
            mock_thread.side_effect = lambda *_args: replacement
            builds_before = mock_thread.call_count
            starts_before = dead_thread.start.call_count

            data = {'dateTime': 1234567890, 'outTemp': 70.0}
            SUT._handle_record('loop', data)

            # A replacement publishing thread is built, marked a daemon, and started.
            self.assertEqual(mock_thread.call_count, builds_before + 1)
            self.assertIs(SUT._thread, replacement)
            self.assertTrue(replacement.daemon)
            self.assertEqual(replacement.start.call_count, 1)
            # The restart is counted, and the record is still queued.
            self.assertEqual(SUT.thread_restarts, 1)
            self.assertEqual(SUT.data_queue.get_nowait(),
                             {'time_stamp': 1234567890, 'type': 'loop', 'data': data})
            # The dead thread is not the one that got started by this call.
            self.assertEqual(dead_thread.start.call_count, starts_before)

    def test_dead_thread_restarted_with_process_when_multiprocess(self):
        with self._service(multiprocess=True) as (SUT, _, mock_process, _):
            replacement = self._kill_thread(SUT, mock.Mock())
            mock_process.side_effect = lambda *_args: replacement
            builds_before = mock_process.call_count

            SUT._handle_record('archive', {'dateTime': 1234567890})

            self.assertEqual(mock_process.call_count, builds_before + 1)
            self.assertIs(SUT._thread, replacement)
            self.assertEqual(SUT.thread_restarts, 1)

    def test_exhausted_restarts_raise_stop_now(self):
        with self._service() as (SUT, mock_thread, _, _):
            self._kill_thread(SUT, mock.Mock())
            builds_before = mock_thread.call_count
            SUT.thread_restarts = SUT.max_thread_restarts

            with self.assertRaises(weewx.StopNow):
                SUT._handle_record('loop', {'dateTime': 1234567890})

            # No replacement is built, nothing is queued, and the count is left as it was.
            self.assertEqual(mock_thread.call_count, builds_before)
            self.assertEqual(SUT.data_queue.qsize(), 0)
            self.assertEqual(SUT.thread_restarts, SUT.max_thread_restarts)

    def test_restart_path_requires_dateTime_while_live_path_defaults_it(self):
        with self._service() as (SUT, mock_thread, _, _):
            replacement = self._kill_thread(SUT, mock.Mock())
            mock_thread.side_effect = lambda *_args: replacement

            # The restarted-thread branch indexes the time stamp, so this raises.
            with self.assertRaises(KeyError):
                SUT._handle_record('loop', {'outTemp': 70.0})

            # With the thread alive the same record is accepted.
            SUT._thread = mock.Mock()
            SUT._thread.is_alive.return_value = True
            SUT._handle_record('loop', {'outTemp': 70.0})
            self.assertEqual(SUT.data_queue.qsize(), 1)

    def test_queue_backlog_is_logged_at_multiples_of_ten(self):
        with self._service() as (SUT, _, _, mock_logger):
            SUT._thread.is_alive.return_value = True
            for _ in range(9):
                SUT.data_queue.put({'dateTime': 1234567890})

            SUT._handle_record('loop', {'dateTime': 1234567890})
            mock_logger.error.assert_not_called()

            SUT._handle_record('loop', {'dateTime': 1234567890})
            mock_logger.error.assert_any_call(None, "Data queue has size of 10.")

    def test_new_loop_packet_hands_a_deep_copy_to_handle_record(self):
        with self._service() as (SUT, _, _, _):
            SUT._handle_record = mock.Mock()
            packet = {'dateTime': 1234567890, 'outTemp': 70.0}

            SUT.new_loop_packet(mock.Mock(packet=packet))

            args = SUT._handle_record.call_args[0]
            self.assertEqual(args[0], 'loop')
            self.assertIsNot(args[1], packet)
            self.assertDictEqual(args[1], packet)

    def test_new_archive_record_hands_a_deep_copy_to_handle_record(self):
        with self._service() as (SUT, _, _, _):
            SUT._handle_record = mock.Mock()
            record = {'dateTime': 1234567890, 'outTemp': 70.0}

            SUT.new_archive_record(mock.Mock(record=record))

            args = SUT._handle_record.call_args[0]
            self.assertEqual(args[0], 'archive')
            self.assertIsNot(args[1], record)
            self.assertDictEqual(args[1], record)

class _RacingQueue:
    """ A data queue that reproduces the CPython 'Empty while items remain' race.

    get() raises Empty on the first call even though the queue holds items, which
    is the case the drain loop must survive:
    https://github.com/python/cpython/issues/87302#issuecomment-3659919391
    """

    def __init__(self, *items):
        self._queue = Queue.Queue()
        for item in items:
            self._queue.put(item)
        self.gets = 0

    def get(self, timeout=None):
        self.gets += 1
        if self.gets == 1:
            raise Queue.Empty
        return self._queue.get(timeout=timeout)

    def get_nowait(self):
        return self._queue.get_nowait()

    def qsize(self):
        return self._queue.qsize()

    def put(self, item):
        self._queue.put(item)


class TestShutDown(ServiceBase):
    # pylint: disable=protected-access

    def test_drains_queue_then_signals_shutdown_and_stops_thread(self):
        with self._service() as (SUT, _, _, _):
            thread = SUT._thread
            thread.is_alive.return_value = False
            for index in range(3):
                SUT.data_queue.put({'time_stamp': index, 'type': 'loop', 'data': {}})

            SUT.shutDown()

            # Everything pending is consumed, and the shutdown marker is the only item left.
            self.assertEqual(SUT.data_queue.qsize(), 1)
            marker = SUT.data_queue.get_nowait()
            self.assertEqual(marker['type'], 'shutdown')
            self.assertEqual(marker['data'], {})
            # The thread is joined with the configured wait, then released.
            thread.join.assert_called_once_with(SUT.wait_for_thread_shutdown)
            self.assertIsNone(SUT._thread)
            # The logger thread is shut down by the logger itself, with the configured wait.
            SUT.logger.shutdown.assert_called_once_with(SUT.wait_for_thread_shutdown)
            SUT.logger.error.assert_not_called()

    def test_drain_retries_when_empty_is_raised_but_items_remain(self):
        with self._service() as (SUT, _, _, _):
            SUT._thread.is_alive.return_value = False
            pending = {'time_stamp': 1, 'type': 'loop', 'data': {}}
            SUT.data_queue = _RacingQueue(pending)

            SUT.shutDown()

            # The false Empty did not end the drain: the pending item was still taken.
            self.assertEqual(SUT.data_queue.gets, 3)
            self.assertEqual(SUT.data_queue.qsize(), 1)
            self.assertEqual(SUT.data_queue.get_nowait()['type'], 'shutdown')
            SUT.logger.error.assert_not_called()

    def test_warns_when_thread_does_not_shut_down(self):
        with self._service() as (SUT, _, _, _):
            thread = SUT._thread
            thread.name = helpers.random_string()
            thread.is_alive.return_value = True

            with mock.patch('user.mqttpublish.log_direct') as mock_log_direct:
                SUT.shutDown()

            # Logged directly: a queued entry is never written once the logger thread stops.
            mock_log_direct.assert_any_call(
                SUT.name, 'ERROR',
                f"{thread.name} did not shut down within {SUT.wait_for_thread_shutdown} seconds.")
            SUT.logger.error.assert_not_called()
            # The reference is dropped even when the thread is still running.
            self.assertIsNone(SUT._thread)

    def test_still_stops_logger_thread_when_no_publishing_thread(self):
        with self._service() as (SUT, _, _, _):
            SUT._thread = None

            SUT.shutDown()

            # The publishing half is skipped entirely.
            self.assertEqual(SUT.data_queue.qsize(), 0)
            # The logger thread is still shut down, via the logger, with the configured wait.
            SUT.logger.shutdown.assert_called_once_with(SUT.wait_for_thread_shutdown)
            SUT.logger.error.assert_not_called()

    def test_cancels_the_logger_queue_join_when_multiprocessing(self):
        with mock.patch('user.mqttpublish.multiprocessing.Queue') as mock_queue:
            with self._service(multiprocess=True) as (SUT, _, _, _):
                SUT._thread = None

                SUT.shutDown()

                # Nothing drains the queue after the logger thread exits, so the
                # interpreter must not wait on its feeder thread.
                mock_queue.return_value.cancel_join_thread.assert_called_once_with()

    def test_logs_shutdown_progress_in_order(self):
        with self._service() as (SUT, _, _, _):
            SUT._thread.is_alive.return_value = False
            for index in range(2):
                SUT.data_queue.put({'time_stamp': index, 'type': 'loop', 'data': {}})
            # Drop the version banner logged by __init__.
            SUT.logger.info.reset_mock()

            with mock.patch('user.mqttpublish.log_direct') as mock_log_direct:
                SUT.shutDown()

            messages = [call[0][1] for call in SUT.logger.info.call_args_list]
            self.assertEqual(messages[0], "Shutting down.")
            self.assertEqual(messages[1], "Discarded 2 queued item(s).")
            self.assertEqual(messages[2], "Shutting down the queue processor.")
            self.assertEqual(messages[3], "Shutting down the logger thread.")
            # The completion is logged directly, because the logger thread has stopped by then.
            mock_log_direct.assert_called_once_with(SUT.name, 'INFO', "MQTTPublish is shut down.")

    def test_an_empty_queue_is_not_reported(self):
        with self._service() as (SUT, _, _, _):
            SUT._thread.is_alive.return_value = False
            SUT.logger.info.reset_mock()

            with mock.patch('user.mqttpublish.log_direct'):
                SUT.shutDown()

            messages = [call[0][1] for call in SUT.logger.info.call_args_list]
            self.assertFalse([message for message in messages if message.startswith("Discarded")])

if __name__ == '__main__':
    helpers.run_tests()
