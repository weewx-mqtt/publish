#    Copyright (c) 2026 Rich Bell <bellrichm@gmail.com>
#
#    See the file LICENSE.txt for your full rights.
#

# pylint: disable=wrong-import-order
# pylint: disable=missing-module-docstring, missing-class-docstring, missing-function-docstring
# pylint: disable=invalid-name

import unittest

import configobj

import helpers

import user.mqttconfigha


class TestMQTTConfigHAConfiguration(unittest.TestCase):
    @staticmethod
    def _validate(section):
        """ Run the structural validator over an MQTTConfigHA section. """
        configuration = user.mqttconfigha.MQTTConfigHAConfiguration()
        error_msgs = []
        warn_msgs = []
        configuration.validate('MQTTConfigHA',
                               "",
                               section,
                               section_configspec=configuration.config_spec['MQTTConfigHA'],
                               section_deprecated_options=user.mqttconfigha.MQTTConfigHAConfiguration.deprecated_options,
                               error_msgs=error_msgs,
                               warn_msgs=warn_msgs)
        return error_msgs, warn_msgs

    def test_the_plugin_configuration_is_its_validator(self):
        self.assertIs(user.mqttconfigha.MQTTConfigHA.configuration,
                      user.mqttconfigha.MQTTConfigHAConfiguration)

    def test_a_valid_configuration_has_no_messages(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'plugin': 'user.mqttconfigha.MQTTConfigHA',
            'enable': 'true',
            'qos': '1',
            'birth_topic': 'homeassistant/status',
            'birth_payload': 'online',
            'lwt_topic': 'homeassistant/status',
            'lwt_payload': 'offline',
            'discovery_topic_prefix': 'homeassistant',
            'devices': {
                'weather': {
                    'enable': 'true',
                    'qos': '1',
                    'retain': 'true',
                    'ignore_fields': 'outTemp',
                    'device': {
                        'name': 'Weather',
                        'manufacturer': 'Acme',
                    },
                    'origin': {
                        'name': 'WeeWX',
                        'sw_version': '1.0',
                    },
                    'component_data': {
                        'defaults': {'device_class': 'temperature'},
                        'outTemp': {'state_class': 'measurement'},
                    },
                    'topics': {'weather/outTemp_F': {}},
                },
            },
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, [])

    def test_the_device_options_may_be_omitted(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'devices': {'weather': {}},
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, [])

    def test_unknown_top_level_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({'nosuchoption': '1'}))

        self.assertEqual(error_msgs, ['Unknown option, MQTTConfigHA-nosuchoption.'])

    def test_unknown_device_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'devices': {'weather': {'bogus': '1'}},
        }))

        self.assertEqual(error_msgs, ['Unknown option, MQTTConfigHA-devices-weather-bogus.'])

    def test_unknown_device_subsection(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'devices': {'weather': {'bogus': {}}},
        }))

        self.assertEqual(error_msgs, ['Unknown option, MQTTConfigHA-devices-weather-bogus.'])

    def test_unknown_component_data_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'devices': {'weather': {'component_data': {'bogus': '1'}}},
        }))

        self.assertEqual(error_msgs,
                         ['Unknown option, MQTTConfigHA-devices-weather-component_data-bogus.'])

    def test_unknown_topics_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'devices': {'weather': {'topics': {'bogus': '1'}}},
        }))

        self.assertEqual(error_msgs,
                         ['Unknown option, MQTTConfigHA-devices-weather-topics-bogus.'])

    def test_unknown_topic_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'devices': {'weather': {'topics': {'weather/outTemp_F': {'bogus': '1'}}}},
        }))

        self.assertEqual(error_msgs,
                         ['Unknown option, MQTTConfigHA-devices-weather-topics-weather/outTemp_F-bogus.'])

    def test_the_placeholder_device_is_required(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'devices': {'REPLACE_ME': {}},
        }))

        self.assertEqual(error_msgs, ['A value is required for MQTTConfigHA-devices-REPLACE_ME.'])

    def test_plugin_level_component_data_is_a_deprecation_warning(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'component_data': {'outTemp': {'device_class': 'temperature'}},
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs,
                         ["'component_data' is deprecated, configure it in each device's section."])

if __name__ == '__main__':
    helpers.run_tests()
