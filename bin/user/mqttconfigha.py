#
#    Copyright (c) 2026 Rich Bell <bellrichm@gmail.com>
#
#    See the file LICENSE.txt for your full rights.
#

""" Plugin to perform Home Assistant MQTT Discovery """

from io import StringIO
import json

import configobj

import weewx.units
import weeutil

from weeutil.weeutil import to_bool, to_int, to_list

import user.mqttcommon
import user.mqttpublish
import user.weewx_common

# hDevice class and unit of measure: https://developers.home-assistant.io/docs/core/entity/sensor/#available-device-classes
DEFAULT_COMPONENT_DATA = """
        [dateTime]
            device_class =  timestamp
            value_template = '{{ as_datetime(value_json.dateTime | default(this.value)) }}'
            icon = mdi:clock
        [usUnits]
            device_class =  enum
            options = 1, 16, 17
        [interval]
        [altimeter]
            device_class =  atmospheric_pressure
            state_class = measurement
        [appTemp]
            device_class =  temperature
            state_class = measurement
        [appTemp1]
            device_class =  temperature
            state_class = measurement
        [barometer]
            device_class =  atmospheric_pressure
            state_class = measurement
        [batteryStatus1]
            device_class =  battery
        [batteryStatus2]
            device_class =  battery
        [batteryStatus3]
            device_class =  battery
        [batteryStatus4]
            device_class =  battery
        [batteryStatus5]
            device_class =  battery
        [batteryStatus6]
            device_class =  battery
        [batteryStatus7]
            device_class =  battery
        [batteryStatus8]
            device_class =  battery
        [cloudbase]
            device_class =  distance
            state_class = measurement
        [co]
            device_class =  carbon_monoxide
            state_class = measurement
        [co2]
            device_class =  carbon_dioxide
            state_class = measurement
        [consBatteryVoltage]
            device_class =  voltage
            state_class = measurement
        [dewpoint]
            device_class =  temperature
            state_class = measurement
        [dewpoint1]
            device_class =  temperature
            state_class = measurement
        [ET]
            device_class =  precipitation
            state_class = measurement
        [extraHumid1]
            device_class =  humidity
            state_class = measurement
        [extraHumid2]
            device_class =  humidity
            state_class = measurement
        [extraHumid3]
            device_class =  humidity
            state_class = measurement
        [extraHumid4]
            device_class =  humidity
            state_class = measurement
        [extraHumid5]
            device_class =  humidity
            state_class = measurement
        [extraHumid6]
            device_class =  humidity
            state_class = measurement
        [extraHumid7]
            device_class =  humidity
            state_class = measurement
        [extraHumid8]
            device_class =  humidity
            state_class = measurement
        [extraTemp1]
            device_class =  temperature
            state_class = measurement
        [extraTemp2]
            device_class =  temperature
            state_class = measurement
        [extraTemp3]
            device_class =  temperature
            state_class = measurement
        [extraTemp4]
            device_class =  temperature
            state_class = measurement
        [extraTemp5]
            device_class =  temperature
            state_class = measurement
        [extraTemp6]
            device_class =  temperature
            state_class = measurement
        [extraTemp7]
            device_class =  temperature
            state_class = measurement
        [extraTemp8]
            device_class =  temperature
            state_class = measurement
        [forecast]
        [hail]
            device_class =  precipitation
            state_class = measurement
        [hailBatteryStatus]
            device_class =  battery
        [hailRate]
            device_class =  precipitation_intensity
            state_class = measurement
        [heatindex]
            device_class =  temperature
            state_class = measurement
        [heatindex1]
            device_class =  temperature
            state_class = measurement
        [heatingTemp]
            device_class =  temperature
            state_class = measurement
        [heatingVoltage]
            device_class =  voltage
            state_class = measurement
        [humidex]
            state_class = measurement
        [humidex1]
            state_class = measurement
        [illuminance]
            device_class =  illuminance
            state_class = measurement
        [inDewpoint]
            device_class =  temperature
            state_class = measurement
        [inHumidity]
            device_class =  humidity
            state_class = measurement
        [inTemp]
            device_class =  temperature
            state_class = measurement
        [inTempBatteryStatus]
            device_class =  battery
        [leafTemp1]
            device_class =  temperature
            state_class = measurement
        [leafTemp2]
            device_class =  temperature
            state_class = measurement
        [leafWet1]
            device_class =  moisture
            state_class = measurement
        [leafWet2]
            device_class =  moisture
            state_class = measurement
        [lightning_distance]
            device_class =  distance
            state_class = measurement
        [lightning_disturber_count]
            state_class = total_increasing
        [lightning_energy]
        [lightning_noise_count]
            state_class = total_increasing
        [lightning_strike_count]
            state_class = total_increasing
        [luminosity]
        [maxSolarRad]
            device_class =  irradiance
            state_class = measurement
        [nh3]
            state_class = measurement
        [no2]
            device_class =  nitrogen_dioxide
            state_class = measurement
        [noise]
            device_class =  sound_pressure
            state_class = measurement
        [o3]
            device_class =  ozone
            state_class = measurement
        [outHumidity]
            device_class =  humidity
            state_class = measurement
        [outTemp]
            device_class =  temperature
            state_class = measurement
        [outTempBatteryStatus]
            device_class =  battery
        [pb]
            state_class = measurement
        [pm10_0]
            device_class =  pm10
            state_class = measurement
        [pm1_0]
            device_class =  pm1
            state_class = measurement
        [pm2_5]
            device_class =  pm25
            state_class = measurement
        [pressure]
            device_class =  atmospheric_pressure
            state_class = measurement
        [radiation]
            device_class =  irradiance
            state_class = measurement
        [rain]
            device_class =  precipitation
            state_class = total
        [rainBatteryStatus]
            device_class =  battery
        [rainRate]
            device_class =  precipitation_intensity
            state_class = measurement
        [referenceVoltage]
            device_class =  voltage
            state_class = measurement
        [rxCheckPercent]
        [signal1]
        [signal2]
        [signal3]
        [signal4]
        [signal5]
        [signal6]
        [signal7]
        [signal8]
        [snow]
            device_class =  precipitation
            state_class = total
        [snowBatteryStatus]
            device_class =  battery
        [snowDepth]
            device_class =  distance
        [snowMoisture]
            device_class =  moisture
        [snowRate]
            device_class =  precipitation_intensity
            state_class =  measurement
        [so2]
            device_class =  sulphur_dioxide
            state_class = measurement
        [soilMoist1]
            device_class =  moisture
        [soilMoist2]
            device_class =  moisture
        [soilMoist3]
            device_class =  moisture
        [soilMoist4]
            device_class =  moisture
        [soilTemp1]
            device_class =  temperature
            state_class = measurement
        [soilTemp2]
            device_class =  temperature
            state_class = measurement
        [soilTemp3]
            device_class =  temperature
            state_class = measurement
        [soilTemp4]
            device_class =  temperature
            state_class = measurement
        [supplyVoltage]
            device_class =  voltage
            state_class = measurement
        [txBatteryStatus]
        [UV]
            state_class = measurement
        [uvBatteryStatus]
            device_class =  battery
        [windBatteryStatus]
            device_class =  battery
        [windchill]
            device_class =  temperature
        [windDir]
            device_class =  wind_direction
            state_class =  measurement_angle
        [windGust]
            device_class =  wind_speed
            state_class = measurement
        [windGustDir]
            device_class = wind_direction
            state_class = measurement_angle
        [windrun]
            device_class = distance
        [windSpeed]
            device_class =  wind_speed
            state_class = measurement
"""

DEFAULT_UNITS = """
        cm = cm
        cm_per_hour = cm/h
        # ToDo: Investigate: cm_per_hour2 is not a valid weewx unit.
        # cm_per_hour2 = cm/h
        degree_C = °C
        degree_F = °F
        degree_K = K
        degree_compass = °
        foot = ft
        gallon = gal
        hPa = hPa
        hour = h
        inHg = inHg
        inch = in
        inch_per_hour = in/h
        kPa = kPa
        kilowatt = kW
        kilowatt_hour = kWh
        km_per_hour = km/h
        km_per_hour2 = km/h
        knot = kn
        knot2 = kn
        liter = L
        lux = lx
        mbar = mbar
        meter = m
        meter_per_second = m/s
        meter_per_second2 = m/s
        microgram_per_meter_cubed = μg/m³
        mile = mi
        mile_per_hour = mph
        mile_per_hour2 = mph
        minute = min
        mm = mm
        mmHg = mmHg
        mm_per_hour = mm/h
        # ToDo: Investigate: mm_per_hour2 is not a valid weewx unit.
        # mm_per_hour2 = mm/h
        percent = %
        # ToDo: Investigate: percent_battery is not a valid weewx unit.
        # percent_battery = %
        ppm = ppm
        second = s
        volt = V
        watt = W
        watt_hour = Wh
        watt_per_meter_squared = W/m²
"""

CONFIG_SPEC_TEXT = """ \
[MQTTConfigHA]
    # The plugin to be used.
    plugin = user.mqttconfigha.MQTTConfigHA

    # Whether the plugin is enabled or not.
    # Valid values: true or false
    # Default is true.
    enable = true

    # The MQTT qos when subscribing to the birth and lwt topics.
    # Valid values: 0, 1, 2
    # Default is 0.
    qos = 0

    # The Home Assistant birth topic.
    # Default is homeassistant/status.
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

    # The Home Assistant devices.
    [[devices]]
        [[[REPLACE_ME]]]
            # Whether the device is enabled or not.
            # Valid values: true or false
            # Default is true.
            enable = true

            # The MQTT qos when publishing the device discovery message.
            # Valid values: 0, 1, 2
            # Default is 0.
            qos = 0

            # The retain value when publishing the device discovery message.
            # Valid values: true or false
            # Default is false.
            retain = false

            # A comma separated list of WeeWX fields that are not configured in Home Assistant.
            ignore_fields =

            # [[[[device]]]] and [[[[origin]]]] map directly to the Home Assistant payloads.
            # [[[[component_data]]]] holds the per-component overrides and their defaults.
            # [[[[topics]]]] names the MQTTPublish topics the device publishes to.
"""

class MQTTConfigHAConfiguration(user.weewx_common.ConfigValidator):  # pylint: disable=too-few-public-methods
    """ Manage the MQTTConfigHA configuration. """

    root_section = 'MQTTConfigHA'
    deprecated_options = {
        'component_data': {
            'deprecated_severity': 'WARN',
            'deprecated_msg': "'component_data' is deprecated, configure it in each device's section.",
        },
    }

    def __init__(self):
        self.config_spec = configobj.ConfigObj(CONFIG_SPEC_TEXT.splitlines())
        self.device_configspec = self.config_spec['MQTTConfigHA']['devices']['REPLACE_ME']

    def _validate_unknown_subsection(self, parent, hierarchy, section, subsection, *,
                                     section_configspec, section_deprecated_options,
                                     error_msgs, warn_msgs):
        # pylint: disable=too-many-arguments
        # A device's subsections are the free-form Home Assistant objects; the stock
        # template walk stops at the device, so they are routed here.
        if section_configspec is self.device_configspec:
            if subsection in ('device', 'origin'):
                return
            if subsection == 'component_data':
                self._validate_component_data(hierarchy, section[subsection], error_msgs)
                return
            if subsection == 'topics':
                self._validate_device_topics(hierarchy, section[subsection], error_msgs)
                return

        super()._validate_unknown_subsection(parent, hierarchy, section, subsection,
                                             section_configspec=section_configspec,
                                             section_deprecated_options=section_deprecated_options,
                                             error_msgs=error_msgs,
                                             warn_msgs=warn_msgs)

    @staticmethod
    def _validate_component_data(hierarchy, component_data, error_msgs):
        """ The component ids and their defaults are free-form; only scalar options are rejected. """
        for key in component_data:
            if key not in component_data.sections:
                error_msgs.append(f"Unknown option, {hierarchy}component_data-{key}.")

    @staticmethod
    def _validate_device_topics(hierarchy, topics, error_msgs):
        """ A topic's section carries no options; the topic name is the whole configuration. """
        for topic in topics:
            if topic not in topics.sections:
                error_msgs.append(f"Unknown option, {hierarchy}topics-{topic}.")
                continue
            for option in topics[topic]:
                if option not in topics[topic].sections:
                    error_msgs.append(f"Unknown option, {hierarchy}topics-{topic}-{option}.")

class MQTTConfigHA(user.mqttpublish.MQTTPlugin):  # pylint: disable=too-many-instance-attributes
    """ Publish Home Assistant MQTT device configuration data. """

    configuration = MQTTConfigHAConfiguration

    def __init__(self, logger_queue, _monitor_config, name, plugin_dict, mqtt_dict, topics, weewx_dict):  # pylint: disable=R0913
        # pylint: disable=R0917
        self.weewx_defaults = weewx_dict.get('defaults', {})

        super().__init__(logger_queue, name, plugin_dict)

        if not self.enabled:
            return

        if 'devices' not in plugin_dict or len(plugin_dict['devices'].sections) == 0:
            raise ValueError("At least one device must be configured.")

        self.lwt_dict = mqtt_dict.get('lwt', {})
        self.topics = topics
        self.defaults = {}
        self.defaults['component_data'] = {}
        self.defaults['units'] = configobj.ConfigObj(StringIO(DEFAULT_UNITS))

        self.state_topics = {}
        self.qos = to_int(plugin_dict.get('qos', 0))
        self.birth_topic = plugin_dict.get('birth_topic', 'homeassistant/status')
        self.birth_payload = plugin_dict.get('birth_payload', 'online').encode('utf-8')
        self.lwt_topic = plugin_dict.get('lwt_topic', 'homeassistant/status')
        self.lwt_payload = plugin_dict.get('lwt_payload', 'offline').encode('utf-8')
        self.discovery_topic_prefix = plugin_dict.get('discovery_topic_prefix', 'homeassistant')
        self.mqtt_config = {}
        self.configuration = configobj.ConfigObj({})
        self.configuration['devices'] = {}

        for device_id in plugin_dict['devices']:
            if not to_bool(plugin_dict['devices'][device_id].get('enable', True)):
                self.logger_queue.put(user.mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                                          f"Device, {device_id}, is not enabled - skipping."))
                continue
            self.logger_queue.put(user.mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                                      f"Device, {device_id}, will be configured in Home Assistant"))

            self._configure_device(device_id, plugin_dict['devices'][device_id], plugin_dict)

    def _configure_device(self, device_id, device_config, plugin_dict):
        """ Configure a single Home Assistant device. """
        self.defaults['component_data'][device_id] = configobj.ConfigObj(StringIO(DEFAULT_COMPONENT_DATA))
        # ToDo: Remove? Backwards compatibility of old location
        weeutil.config.merge_config(self.defaults['component_data'][device_id], plugin_dict.get('component_data', {}))
        # Now, get the correct location and override any other data
        weeutil.config.merge_config(self.defaults['component_data'][device_id],
                                    device_config.get('component_data', {}))
        self.state_topics[device_id] = {}
        self.configuration['devices'][device_id] = {}

        device_data = {}
        if self.lwt_dict is not None and to_bool(self.lwt_dict.get('enable', True)):
            device_data['availability_topic'] = self.lwt_dict.get('topic', 'status')
        device_data['components'] = {}

        device_data['origin'] = weeutil.config.deep_copy(device_config.get('origin', configobj.ConfigObj({})))
        if 'name' not in device_data['origin']:
            device_data['origin']['name'] = 'WeeWX'

        device_data['device'] = weeutil.config.deep_copy(device_config.get('device', configobj.ConfigObj({})))
        device_data['device']['identifiers'] = device_id
        if 'name' not in device_data['device']:
            device_data['device']['name'] = device_id

        self.configuration['devices'][device_id] = device_data

        self._configure_state_topics(device_id, device_config)

        self.mqtt_config[device_id] = {}
        self.mqtt_config[device_id]['ignore_fields'] = to_list(device_config.get('ignore_fields', []))
        self.mqtt_config[device_id]['qos'] = to_int(device_config.get('qos', 0))
        self.mqtt_config[device_id]['retain'] = to_bool(device_config.get('retain', False))

    def _configure_state_topics(self, device_id, device_config):
        """ Validate the device topics and build the state topics map. """
        if 'state_topic' in device_config:
            raise ValueError("'state_topic' has been removed.")
        if 'topics' not in device_config:
            raise ValueError("'topics' is required.")
        if len(device_config['topics'].sections) == 0:
            raise ValueError("one 'topic' is required.")

        self.state_topics[device_id] = {}
        for state_topic in device_config['topics']:
            if state_topic not in self.topics:
                raise ValueError(f"Unknown topic, {state_topic}.")
            self.state_topics[device_id][state_topic] = {}
            self.state_topics[device_id][state_topic]['type'] = self.topics[state_topic]['type']

    def get_callbacks(self):
        """ The callbacks. """
        if not self.enabled:
            return []

        return [
            {
                'on_mqtt_connect': {
                    'timing': 'immediate',
                    'callback': self.on_mqtt_connect
                }
            },
            {
                'on_mqtt_message': {
                    'timing': 'immediate',
                    'callback': self.on_mqtt_message
                },
                'update_record': {
                    'timing': 'delay',
                    'callback': self.update_record
                },
            },
        ]

    def on_mqtt_message(self, client, userdata, msg):
        """ Handle the MQTT on_message callback. """
        self.logger_queue.put(user.mqttcommon.Logger.create_entry(self.name, 'DEBUG', None, f"Received: {userdata} {msg}"))
        if msg.topic == self.birth_topic and msg.payload == self.birth_payload:
            self.logger_queue.put(user.mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                                      f"Received 'birth message' {msg.payload} "
                                                                      f"on topic: {msg.topic}."))
            for device_id in self.configuration['devices']:
                self.publish_record(client, device_id)
        elif msg.topic == self.lwt_topic and msg.payload == self.lwt_payload:
            self.logger_queue.put(user.mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                                      f"Received LWT {msg.payload} on topic: {msg.topic}."))
        else:
            self.logger_queue.put(user.mqttcommon.Logger.create_entry(self.name, 'ERROR', None,
                                                                      f"Received invalid {msg.payload} on topic: {msg.topic}."))

    def on_mqtt_connect(self, mqtt_client, _userdata, _flags, _reason_code, _properties):
        """ Handle the MQTT on_connect callback. """
        (result, mid) = mqtt_client.subscribe(self.birth_topic, self.qos)
        self.logger_queue.put(user.mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                                  f"Subscribing to {self.birth_topic}, "
                                                                  f"mid {int(mid)}, "
                                                                  f"result code {int(result)}."))

        (result, mid) = mqtt_client.subscribe(self.lwt_topic, self.qos)
        self.logger_queue.put(user.mqttcommon.Logger.create_entry(self.name, 'INFO', None,
                                                                  f"Subscribing to {self.lwt_topic}, "
                                                                  f"mid {int(mid)}, "
                                                                  f"result code {int(result)}."))

    def update_record(self, mqtt_client, topic, data, unit_system, _qos, _retain):
        """ Run code when MQTT message is published. """
        for device_id in self.configuration['devices']:
            if topic in self.state_topics[device_id]:
                if self._update_device_components(device_id, topic, data, unit_system):
                    self.publish_record(mqtt_client, device_id)

    def _update_device_components(self, device_id, topic, data, unit_system):
        """ Build any new components for the device's fields. Returns True if any were built. """
        new_component = False
        for field in data:
            if field in self.mqtt_config[device_id].get('ignore_fields', []):
                continue
            if field not in self.configuration['devices'][device_id]['components']:
                new_component = True
                self._build_component(device_id, topic, field, unit_system)
        return new_component

    def _build_component(self, device_id, topic, field, unit_system):
        """ Build the Home Assistant discovery configuration for a single field. """
        if self.state_topics[device_id][topic]['type'] == 'individual':
            state_topic = f'{topic}/{field}'
            value_template = '{{ value }}'
        else:
            state_topic = topic
            value_template = '{{ value_json.' + field + ' | default(this.state) }}'

        self.configuration['devices'][device_id]['components'][field] = {
            'state_topic': state_topic,
            'platform': 'sensor',
            'value_template': value_template,
            'unique_id': f'{device_id}_{field}',
            'name': self.weewx_defaults['Labels']['Generic'].get(field, field),
        }
        unit_of_measurement = self._resolve_unit_of_measurement(device_id, topic, field, unit_system)
        if unit_of_measurement:
            self.configuration['devices'][device_id]['components'][field]['unit_of_measurement'] = unit_of_measurement
        device_class = self.defaults['component_data'][device_id].get(field, {}).get('device_class')
        if device_class and unit_of_measurement is not None:
            self.configuration['devices'][device_id]['components'][field]['device_class'] = device_class
        state_class = self.defaults['component_data'][device_id].get(field, {}).get('state_class')
        if state_class:
            self.configuration['devices'][device_id]['components'][field]['state_class'] = state_class

        weeutil.config.merge_config(self.configuration['devices'][device_id]['components'][field],
                                    self.defaults['component_data'][device_id].get('defaults', {}))
        weeutil.config.merge_config(self.configuration['devices'][device_id]['components'][field],
                                    self.defaults['component_data'][device_id].get(field, {}))
        self.logger_queue.put(user.mqttcommon.Logger.create_entry(
            self.name, 'INFO', None,
            (f"New device configuration {field}: "
             f"{self.configuration['devices'][device_id]['components'][field]}")))

    def _resolve_unit_of_measurement(self, device_id, topic, field, unit_system):
        """ Determine the unit of measurement for a field. """
        unit_of_measurement = self.defaults['component_data'][device_id].get('unit_of_measurement', None)
        if unit_of_measurement is None:
            # Need to 'lookup' the field and see if it has been converted to a different unit
            fieldinfo = self.topics[topic]['fields'].get(field, {})
            unit = fieldinfo.get('unit', None)
            if unit is None:
                (unit, _) = weewx.units.getStandardUnitType(unit_system, field)
            if unit:
                unit_of_measurement = self.defaults['units'].get(unit)
        return unit_of_measurement

    def publish_record(self, mqtt_client, device_id):
        """ Publish the HA device discovery configuration data. """
        payload = json.dumps(self.configuration['devices'][device_id])
        topic = f'{self.discovery_topic_prefix}/device/{device_id}/config'
        mqtt_message_info = mqtt_client.publish(topic,
                                                payload,
                                                qos=self.mqtt_config[device_id]['qos'],
                                                retain=self.mqtt_config[device_id]['retain'])
        self.logger_queue.put(user.mqttcommon.Logger.create_entry(self.name, 'DEBUG', None,
                                                                  f"publishing: {mqtt_message_info.mid} {topic} {payload}"))
