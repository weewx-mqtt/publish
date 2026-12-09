#    Copyright (c) 2026 Rich Bell <bellrichm@gmail.com>
#
#    See the file LICENSE.txt for your full rights.
#

# pylint: disable=wrong-import-order
# pylint: disable=missing-module-docstring, missing-class-docstring, missing-function-docstring
# pylint: disable=invalid-name

import unittest
import mock

import configobj

import helpers

import user.mqttarchivevalues

import weewx
import weewx.units

class Test_MQTTArchiveValues(unittest.TestCase):
    @staticmethod
    def _make_plugin(plugin_dict):
        logger_queue = mock.Mock()
        plugin_config = configobj.ConfigObj(plugin_dict)
        plugin = user.mqttarchivevalues.MQTTArchiveValues(logger_queue,
                                                          None,
                                                          helpers.random_string(),
                                                          plugin_config,
                                                          None,
                                                          None,
                                                          None)
        return plugin, logger_queue

    @staticmethod
    def _seed_archive(plugin, archive_data):
        plugin.on_weewx_data({'type': 'archive', 'data': archive_data})

    def test_init_disabled(self):
        plugin, logger_queue = self._make_plugin({'enable': False, 'topics': {'topic': {}}})

        self.assertFalse(plugin.enabled)
        self.assertEqual(logger_queue.put.call_count, 1)

    def test_get_callbacks(self):
        plugin, _ = self._make_plugin({'topics': {'topic': {}}})

        callbacks = plugin.get_callbacks()

        expected_callbacks = [
            {
                'on_weewx_data': {
                    'timing': 'immediate',
                    'callback': plugin.on_weewx_data
                },
                'update_record': {
                    'timing': 'delay',
                    'callback': plugin.update_record
                },
            },
        ]
        self.assertEqual(callbacks, expected_callbacks)

    def test_get_callbacks_disabled(self):
        plugin, _ = self._make_plugin({'enable': False, 'topics': {'topic': {}}})

        self.assertEqual(plugin.get_callbacks(), [])

    def test_on_weewx_data_archive(self):
        plugin, _ = self._make_plugin({'topics': {'topic': {}}})
        archive_data = {'dateTime': 1771939800, 'usUnits': weewx.METRIC, 'outTemp': 100}

        self._seed_archive(plugin, archive_data)

        self.assertEqual(plugin.archive_data, archive_data)

    def test_on_weewx_data_non_archive(self):
        plugin, _ = self._make_plugin({'topics': {'topic': {}}})

        plugin.on_weewx_data({'type': 'loop', 'data': {'outTemp': 100}})

        self.assertEqual(plugin.archive_data, {})

    def test_update_record_converts_units(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {}}})
        self._seed_archive(plugin, {'usUnits': weewx.METRIC, 'outTemp': 100})

        record = {'usUnits': weewx.METRIC}
        plugin.update_record(None, topic, record, weewx.US, None, None)

        self.assertEqual(record['outTemp'], 212.0)

    def test_update_record_topic_not_configured(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {}}})
        self._seed_archive(plugin, {'usUnits': weewx.METRIC, 'outTemp': 100})

        record = {'usUnits': weewx.METRIC}
        plugin.update_record(None, helpers.random_string(), record, weewx.US, None, None)

        self.assertNotIn('outTemp', record)

    def test_update_record_ignore_fields(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {}}, 'ignore_fields': ['outTemp']})
        self._seed_archive(plugin, {'usUnits': weewx.METRIC, 'outTemp': 100, 'outHumidity': 50})

        record = {'usUnits': weewx.METRIC}
        plugin.update_record(None, topic, record, weewx.US, None, None)

        self.assertNotIn('outTemp', record)
        self.assertIn('outHumidity', record)

    def test_update_record_add_fields(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {}}, 'add_fields': ['outHumidity']})
        self._seed_archive(plugin, {'usUnits': weewx.METRIC, 'outTemp': 100, 'outHumidity': 50})

        record = {'usUnits': weewx.METRIC}
        plugin.update_record(None, topic, record, weewx.US, None, None)

        self.assertNotIn('outTemp', record)
        self.assertIn('outHumidity', record)

    def test_update_record_topic_ignore_fields(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {'ignore_fields': 'outTemp'}}})
        self._seed_archive(plugin, {'usUnits': weewx.METRIC, 'outTemp': 100, 'outHumidity': 50})

        record = {'usUnits': weewx.METRIC}
        plugin.update_record(None, topic, record, weewx.US, None, None)

        self.assertNotIn('outTemp', record)
        self.assertIn('outHumidity', record)

    def test_update_record_topic_add_fields(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {'add_fields': 'outHumidity'}}})
        self._seed_archive(plugin, {'usUnits': weewx.METRIC, 'outTemp': 100, 'outHumidity': 50})

        record = {'usUnits': weewx.METRIC}
        plugin.update_record(None, topic, record, weewx.US, None, None)

        self.assertNotIn('outTemp', record)
        self.assertIn('outHumidity', record)

    def test_update_record_topic_overrides_plugin_level(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {'ignore_fields': 'outHumidity'}},
                                       'ignore_fields': ['outTemp']})
        self._seed_archive(plugin, {'usUnits': weewx.METRIC, 'outTemp': 100, 'outHumidity': 50})

        record = {'usUnits': weewx.METRIC}
        plugin.update_record(None, topic, record, weewx.US, None, None)

        self.assertIn('outTemp', record)
        self.assertNotIn('outHumidity', record)

    def test_plugin_level_options_are_deprecated(self):
        topic = helpers.random_string()
        _plugin, logger_queue = self._make_plugin({'topics': {topic: {}}, 'ignore_fields': ['outTemp']})

        messages = [call[0][0]['msg_text'] for call in logger_queue.put.call_args_list]
        self.assertIn("Plugin level 'ignore_fields' and 'add_fields' are deprecated, "
                      "configure them in the topic's section.", messages)

    def test_update_record_none_value(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {}}})
        self._seed_archive(plugin, {'usUnits': weewx.METRIC, 'outTemp': None})

        record = {'usUnits': weewx.METRIC}
        plugin.update_record(None, topic, record, weewx.US, None, None)

        self.assertNotIn('outTemp', record)

    def test_update_record_existing_value_not_overwritten(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {}}})
        self._seed_archive(plugin, {'usUnits': weewx.METRIC, 'outTemp': 100})

        record = {'usUnits': weewx.METRIC, 'outTemp': 999}
        plugin.update_record(None, topic, record, weewx.US, None, None)

        self.assertEqual(record['outTemp'], 999)

    def test_update_record_no_archive_data(self):
        topic = helpers.random_string()
        plugin, _ = self._make_plugin({'topics': {topic: {}}})

        record = {'usUnits': weewx.METRIC}
        plugin.update_record(None, topic, record, weewx.US, None, None)

        self.assertEqual(record, {'usUnits': weewx.METRIC})

class TestMQTTArchiveValuesConfiguration(unittest.TestCase):
    @staticmethod
    def _validate(section):
        """ Run the structural validator over an MQTTArchiveValues section. """
        configuration = user.mqttarchivevalues.MQTTArchiveValuesConfiguration()
        error_msgs = []
        warn_msgs = []
        configuration.validate('MQTTArchiveValues',
                               "",
                               section,
                               section_configspec=configuration.config_spec['MQTTArchiveValues'],
                               section_deprecated_options=user.mqttarchivevalues.MQTTArchiveValuesConfiguration.deprecated_options,
                               error_msgs=error_msgs,
                               warn_msgs=warn_msgs)
        return error_msgs, warn_msgs

    def test_the_plugin_configuration_is_its_validator(self):
        self.assertIs(user.mqttarchivevalues.MQTTArchiveValues.configuration,
                      user.mqttarchivevalues.MQTTArchiveValuesConfiguration)

    def test_a_valid_configuration_has_no_messages(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'plugin': 'user.mqttarchivevalues.MQTTArchiveValues',
            'enable': 'true',
            'topics': {
                'weather': {
                    'ignore_fields': 'outTemp',
                    'add_fields': 'outHumidity',
                },
            },
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, [])

    def test_unknown_top_level_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({'nosuchoption': '1'}))

        self.assertEqual(error_msgs, ['Unknown option, MQTTArchiveValues-nosuchoption.'])

    def test_unknown_topic_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'topics': {'weather': {'bogus': '2'}},
        }))

        self.assertEqual(error_msgs, ['Unknown option, MQTTArchiveValues-topics-weather-bogus.'])

    def test_the_placeholder_topic_is_required(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'topics': {'REPLACE_ME': {}},
        }))

        self.assertEqual(error_msgs, ['A value is required for MQTTArchiveValues-topics-REPLACE_ME.'])

    def test_a_plugin_level_option_is_a_deprecation_warning(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'ignore_fields': 'outTemp',
            'add_fields': 'outHumidity',
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, ["'ignore_fields' is deprecated, configure it in the topic's section.",
                                     "'add_fields' is deprecated, configure it in the topic's section."])

if __name__ == '__main__':
    helpers.run_tests()
