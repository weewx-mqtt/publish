#
#    Copyright (c) 2026 Rich Bell <bellrichm@gmail.com>
#
#    See the file LICENSE.txt for your full rights.
#

""" Plugin to copy archive values into data being published. """

# ###################################################################################################################################
#
# WeeWX does not 'publish' archive records in real time. There is a built-in (configurable) delay.
# But it does keep 'publishing' loop packets in real time.
# This means that the loop packets 'published' during this delay will have the archive record data from the previous archive period.
# There is nothing MQTTArchiveValues can do about that
#
# ###################################################################################################################################

import configobj

from weeutil.weeutil import to_list
import weewx

import user.mqttcommon
import user.mqttpublish
import user.weewx_common

CONFIG_SPEC_TEXT = """ \
[MQTTArchiveValues]
    # The plugin to be used.
    plugin = user.mqttarchivevalues.MQTTArchiveValues

    # Whether the plugin is enabled or not.
    # Valid values: true or false
    # Default is true.
    enable = true

    # The topics that the archive values are added to.
    [[topics]]
        [[[REPLACE_ME]]]
            # A comma separated list of fields that are not to be added to the data being published.
            ignore_fields =

            # A comma separated list of fields that are to be added to the data being published.
            add_fields =
"""

class MQTTArchiveValuesConfiguration(user.weewx_common.ConfigValidator):  # pylint: disable=too-few-public-methods
    """ Manage the MQTTArchiveValues configuration. """

    root_section = 'MQTTArchiveValues'
    templated_section_name = 'topics'

    # The plugin level options predate the per-topic form, and are still applied to every topic.
    deprecated_options = {
        'ignore_fields': {
            'deprecated_severity': 'WARN',
            'deprecated_msg': "'ignore_fields' is deprecated, configure it in the topic's section.",
        },
        'add_fields': {
            'deprecated_severity': 'WARN',
            'deprecated_msg': "'add_fields' is deprecated, configure it in the topic's section.",
        },
    }

    def __init__(self):
        self.config_spec = configobj.ConfigObj(CONFIG_SPEC_TEXT.splitlines())

    def _validate_templated_subsection(self, parent, hierarchy, section, *,
                                       section_configspec, section_deprecated_options,
                                       error_msgs, warn_msgs, reserved_subsection_name=None):
        # pylint: disable=too-many-arguments
        self.validate(parent, hierarchy, section,
                      section_configspec=section_configspec,
                      section_deprecated_options=section_deprecated_options,
                      error_msgs=error_msgs,
                      warn_msgs=warn_msgs)

class MQTTArchiveValues(user.mqttpublish.MQTTPlugin):
    """ Copy archive values into the data being published. """

    configuration = MQTTArchiveValuesConfiguration

    def __init__(self, logger_queue, _monitor_config, name, plugin_dict, _mqtt_dict, _topics, _weewx_dict):
        super().__init__(logger_queue, name, plugin_dict)

        if not self.enabled:
            return

        # The plugin level options are the default for every topic; a topic can override them.
        self.ignore_fields = to_list(self.plugin_dict.get('ignore_fields', []))
        self.add_fields = to_list(self.plugin_dict.get('add_fields', []))
        if self.ignore_fields or self.add_fields:
            self.logger_queue.put(user.mqttcommon.Logger.create_entry(
                self.name, 'INFO', None,
                "Plugin level 'ignore_fields' and 'add_fields' are deprecated, configure them in the topic's section."))

        # ToDo: check that these are mutually exclusive
        self.topics = {}
        for topic in self.plugin_dict['topics']:
            topic_dict = self.plugin_dict['topics'][topic]
            self.topics[topic] = {
                'ignore_fields': to_list(topic_dict.get('ignore_fields', self.ignore_fields)),
                'add_fields': to_list(topic_dict.get('add_fields', self.add_fields)),
            }

        self.archive_data = {}

    def get_callbacks(self):
        """ The callbacks. """
        if not self.enabled:
            return []

        return [
            {
                'on_weewx_data': {
                    'timing': 'immediate',
                    'callback': self.on_weewx_data
                },
                'update_record': {
                    'timing': 'delay',
                    'callback': self.update_record
                },
            },
        ]

    def on_weewx_data(self, data):
        """ Run code when MQTT record is updated. """
        if data['type'] == 'archive':
            self.archive_data = data['data']

    def update_record(self, _mqtt_client, topic, data, units, _qos, _retain):
        """ Run code when MQTT record is updated. """
        if topic not in self.topics:
            return

        topic_config = self.topics[topic]
        for fieldname in self.archive_data:
            self._copy_archive_value(fieldname, data, units, topic_config)

    def _copy_archive_value(self, fieldname, data, units, topic_config):
        """ Copy one archive value into the record, converting its unit if needed. """
        if topic_config['add_fields'] and fieldname not in topic_config['add_fields']:
            return
        if fieldname in topic_config['ignore_fields']:
            return
        if fieldname in data or self.archive_data[fieldname] is None:
            return

        (to_unit, _) = weewx.units.getStandardUnitType(units, fieldname)
        (from_unit, from_group) = weewx.units.getStandardUnitType(self.archive_data['usUnits'], fieldname)
        from_tuple = (self.archive_data[fieldname], from_unit, from_group)
        data[fieldname] = weewx.units.convert(from_tuple, to_unit)[0]
