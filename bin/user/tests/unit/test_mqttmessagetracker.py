#    Copyright (c) 2026 Rich Bell <bellrichm@gmail.com>
#
#    See the file LICENSE.txt for your full rights.
#

# pylint: disable=wrong-import-order
# pylint: disable=missing-module-docstring, missing-class-docstring, missing-function-docstring
# pylint: disable=invalid-name
import os
import tempfile
import time
import unittest

import configobj
import mock
import paho.mqtt.client as mqtt

import helpers

import user.mqttmessagetracker
import weedb


def log_entries(queue):
    """ The entries queued for logging. """
    return [call[0][0] for call in queue.put.call_args_list]


def log_texts(queue):
    """ The message text of each queued log entry. """
    return [entry['msg_text'] for entry in log_entries(queue)]


def publishing_client(mid=11, rc=0):
    """ A client mock whose publish acknowledges with a message id and result code. """
    client = mock.Mock()
    client.publish.return_value = mock.Mock(mid=mid, rc=rc)
    return client

TRACKED_TOPICS = ('topic', 'topic/one', 'topic/two', 'a', 'b', 'c', 'first', 'second', 'old', 'new')


def topics_config(topics):
    """ Build a [[topics]] section from a list of names or a dict of options. """
    if isinstance(topics, dict):
        return {topic: dict(options) for topic, options in topics.items()}
    return {topic: {'enable': True} for topic in topics}


class TestReadConfig(unittest.TestCase):
    def test_missing_file(self):
        with self.assertRaises(user.mqttmessagetracker.TrackerConfigError):
            user.mqttmessagetracker.read_config('/does/not/exist/weewx.conf')

    def test_supplies_weewx_root(self):
        # The tools read weewx.conf themselves, so they must supply WEEWX_ROOT the
        # way that WeeWX does, or SQLITE_ROOT cannot be resolved.
        with tempfile.TemporaryDirectory() as temp_dir:  # pylint: disable=consider-using-with
            config_file = os.path.join(temp_dir, 'weewx.conf')
            with open(config_file, 'w', encoding='utf-8') as file_object:
                file_object.write(
                    "[DataBindings]\n"
                    "    [[tracker_binding]]\n"
                    "        database = tracker\n"
                    "[Databases]\n"
                    "    [[tracker]]\n"
                    "        database_name = tracker.sdb\n"
                    "        database_type = SQLite\n"
                    "[DatabaseTypes]\n"
                    "    [[SQLite]]\n"
                    "        driver = weedb.sqlite\n"
                    "        SQLITE_ROOT = archive\n"
                    "[MQTTMessageTracker]\n"
                    "    data_binding = tracker_binding\n")

            config = user.mqttmessagetracker.read_config(config_file)
            _plugin_dict, database_dict, table = user.mqttmessagetracker.tool_config(config)

            self.assertEqual(config['WEEWX_ROOT'], temp_dir)
            self.assertEqual(database_dict['SQLITE_ROOT'], os.path.join(temp_dir, 'archive'))
            self.assertEqual(database_dict['database_name'], 'tracker.sdb')
            self.assertEqual(table, 'mqtt_message_tracker')


def make_row(row_id, topic, status, published_ts, origin_id=None, attempt=None):
    """ A row as the republish selection sees it. """
    return {'id': row_id, 'topic': topic, 'status': status, 'published_ts': published_ts,
            'origin_id': origin_id, 'attempt': attempt}


class TestSelectAfterLastSuccess(unittest.TestCase):
    def test_republishes_the_tail_after_the_last_success(self):
        rows = [
            make_row('confirmed-1', 'topic', user.mqttmessagetracker.STATUS_CONFIRMED, 1),
            make_row('failed', 'topic', user.mqttmessagetracker.STATUS_FAILED, 2),
            make_row('confirmed-2', 'topic', user.mqttmessagetracker.STATUS_CONFIRMED, 3),
            make_row('unconfirmed', 'topic', user.mqttmessagetracker.STATUS_UNCONFIRMED, 4),
            make_row('failed-2', 'topic', user.mqttmessagetracker.STATUS_FAILED, 5),
        ]

        selected = user.mqttmessagetracker.select_after_last_success(rows)

        self.assertEqual([row['id'] for row in selected], ['unconfirmed', 'failed-2'])

    def test_no_success_republishes_every_failed_and_unconfirmed_row(self):
        rows = [
            make_row('unconfirmed', 'topic', user.mqttmessagetracker.STATUS_UNCONFIRMED, 2),
            make_row('failed', 'topic', user.mqttmessagetracker.STATUS_FAILED, 1),
            make_row('inflight', 'topic', user.mqttmessagetracker.STATUS_INFLIGHT, 3),
        ]

        selected = user.mqttmessagetracker.select_after_last_success(rows)

        self.assertEqual([row['id'] for row in selected], ['failed', 'unconfirmed'])

    def test_the_boundary_is_per_topic(self):
        rows = [
            make_row('a-confirmed', 'a', user.mqttmessagetracker.STATUS_CONFIRMED, 1),
            make_row('a-failed', 'a', user.mqttmessagetracker.STATUS_FAILED, 2),
            make_row('b-confirmed', 'b', user.mqttmessagetracker.STATUS_CONFIRMED, 10),
            make_row('b-failed', 'b', user.mqttmessagetracker.STATUS_FAILED, 11),
        ]

        selected = user.mqttmessagetracker.select_after_last_success(rows)

        self.assertEqual([row['id'] for row in selected], ['a-failed', 'b-failed'])

    def test_a_confirmed_republish_confirms_the_original_without_moving_the_boundary(self):
        rows = [
            make_row('origin', 'topic', user.mqttmessagetracker.STATUS_UNCONFIRMED, 1),
            make_row('republish', 'topic', user.mqttmessagetracker.STATUS_CONFIRMED, 10, origin_id='origin'),
            make_row('failed', 'topic', user.mqttmessagetracker.STATUS_FAILED, 2),
        ]

        selected = user.mqttmessagetracker.select_after_last_success(rows)

        # The republish's published_ts must not hide the older failed row.
        self.assertEqual([row['id'] for row in selected], ['failed'])

    def test_an_origin_is_republished_once(self):
        rows = [
            make_row('origin', 'topic', user.mqttmessagetracker.STATUS_UNCONFIRMED, 1),
            make_row('republish-1', 'topic', user.mqttmessagetracker.STATUS_UNCONFIRMED, 2, origin_id='origin'),
            make_row('republish-2', 'topic', user.mqttmessagetracker.STATUS_FAILED, 3, origin_id='origin'),
        ]

        selected = user.mqttmessagetracker.select_after_last_success(rows)

        self.assertEqual([row['id'] for row in selected], ['origin'])

    def test_include_before_last_success_republishes_earlier_rows(self):
        rows = [
            make_row('confirmed-1', 'topic', user.mqttmessagetracker.STATUS_CONFIRMED, 1),
            make_row('failed-before', 'topic', user.mqttmessagetracker.STATUS_FAILED, 2),
            make_row('confirmed-2', 'topic', user.mqttmessagetracker.STATUS_CONFIRMED, 3),
            make_row('failed-after', 'topic', user.mqttmessagetracker.STATUS_FAILED, 4),
        ]

        selected = user.mqttmessagetracker.select_after_last_success(
            rows, include_before_last_success=True)

        self.assertEqual([row['id'] for row in selected], ['failed-before', 'failed-after'])

    def test_a_sent_republish_keeps_the_message_out_of_the_queue(self):
        rows = [
            make_row('origin', 'topic', user.mqttmessagetracker.STATUS_FAILED, 1),
            make_row('republish', 'topic', user.mqttmessagetracker.STATUS_INFLIGHT, 2,
                     origin_id='origin', attempt=1),
        ]

        selected = user.mqttmessagetracker.select_after_last_success(rows)

        self.assertEqual(selected, [])

    def test_a_forced_failed_republish_does_not_undo_confirmation(self):
        rows = [
            make_row('origin', 'topic', user.mqttmessagetracker.STATUS_CONFIRMED, 1),
            make_row('republish', 'topic', user.mqttmessagetracker.STATUS_FAILED, 2,
                     origin_id='origin', attempt=1),
        ]

        selected = user.mqttmessagetracker.select_after_last_success(rows)

        self.assertEqual(selected, [])

    def test_a_message_is_positioned_by_its_original_publish(self):
        rows = [
            make_row('confirmed', 'topic', user.mqttmessagetracker.STATUS_CONFIRMED, 3),
            make_row('origin', 'topic', user.mqttmessagetracker.STATUS_FAILED, 1),
            make_row('republish', 'topic', user.mqttmessagetracker.STATUS_FAILED, 5,
                     origin_id='origin', attempt=1),
        ]

        selected = user.mqttmessagetracker.select_after_last_success(rows)

        self.assertEqual(selected, [])


class TestMQTTMessageTracker(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.addCleanup(self.temp_dir.cleanup)

        self.database_dict = {
            'driver': 'weedb.sqlite',
            'database_name': 'tracker.sdb',
            'SQLITE_ROOT': self.temp_dir.name,
        }

        self.config_dict = configobj.ConfigObj({
            'WEEWX_ROOT': self.temp_dir.name,
            'DataBindings': {
                'tracker_binding': {
                    'database': 'tracker',
                },
            },
            'Databases': {
                'tracker': self.database_dict,
            },
        })
        self.weewx_dict = {'config_dict': self.config_dict}

    def _make_plugin(self, plugin_dict=None, set_binding=True, topics=TRACKED_TOPICS, publish_topics=None,
                     mqtt_dict=None):
        plugin_dict = dict(plugin_dict or {})
        if set_binding:
            plugin_dict.setdefault('data_binding', 'tracker_binding')
        if topics is not None:
            plugin_dict['topics'] = topics_config(topics)

        logger_queue = mock.Mock()
        plugin = user.mqttmessagetracker.MQTTMessageTracker(logger_queue,
                                                            None,
                                                            'MQTTMessageTracker',
                                                            configobj.ConfigObj(plugin_dict),
                                                            mqtt_dict,
                                                            publish_topics,
                                                            self.weewx_dict)
        self.addCleanup(plugin.shutdown)
        return plugin, logger_queue

    def _rows(self, table='mqtt_message_tracker'):
        connection = weedb.connect(self.database_dict)
        try:
            cursor = connection.cursor()
            cursor.execute(f"SELECT id, mid, dateTime, published_ts, arrived_ts, status, unconfirmed_ts, "
                           f"origin_id, attempt, clientid, topic, qos, retain, rc, payload, payload_encoding "
                           f"FROM {table} ORDER BY published_ts, id")
            columns = [description[0] for description in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]
        finally:
            connection.close()

    def _wait_for(self, predicate, timeout=5):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                rows = self._rows()
            except weedb.DatabaseError:
                rows = []
            if predicate(rows):
                return rows
            time.sleep(0.01)
        self.fail("The tracker did not reach the expected state.")

    def _wait_for_rows(self, count, timeout=5):
        return self._wait_for(lambda rows: len(rows) >= count, timeout)

    def _wait_for_log(self, logger_queue, text, timeout=5):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if any(text in call[0][0]['msg_text'] for call in logger_queue.put.call_args_list):
                return
            time.sleep(0.01)
        self.fail(f"The log did not contain {text!r}.")

    def _insert_sent_row(self, mid, payload):
        connection = weedb.connect(self.database_dict)
        try:
            with weedb.Transaction(connection) as cursor:
                cursor.execute("INSERT INTO mqtt_message_tracker "
                               "(id, mid, dateTime, published_ts, arrived_ts, status, unconfirmed_ts, "
                               "topic, qos, retain, rc, payload) "
                               "VALUES (?, ?, ?, ?, NULL, ?, NULL, ?, ?, ?, ?, ?)",
                               ('a' * 32, mid, 1, time.time(), 'inflight', 'topic', 0, 0, 0, payload))
        finally:
            connection.close()

    def _insert_row(self, row):
        try:
            weedb.create(self.database_dict)
        except weedb.DatabaseExistsError:
            pass
        connection = weedb.connect(self.database_dict)
        try:
            connection.execute(user.mqttmessagetracker.CREATE_TABLE.format(
                table='mqtt_message_tracker'))
            with weedb.Transaction(connection) as cursor:
                cursor.execute("INSERT INTO mqtt_message_tracker "
                               "(id, mid, dateTime, published_ts, arrived_ts, status, unconfirmed_ts, "
                               "origin_id, attempt, clientid, topic, qos, retain, rc, payload, "
                               "payload_encoding) "
                               "VALUES (?, ?, ?, ?, NULL, ?, NULL, ?, ?, NULL, ?, ?, ?, ?, ?, ?)",
                               (row['id'], row['mid'], row['dateTime'], row['published_ts'],
                                row['status'], row['origin_id'], row['attempt'], row['topic'],
                                row['qos'], row['retain'], row['rc'], row['payload'],
                                row['payload_encoding']))
        finally:
            connection.close()

    def _prune(self, plugin, now):
        connection = weedb.connect(self.database_dict)
        try:
            plugin.tracker._prune(connection, now)  # pylint: disable=protected-access
        finally:
            connection.close()

    def _chain_row(self, row_id, published_ts, status, origin_id=None, attempt=None):
        return {'id': row_id, 'mid': 1, 'dateTime': 1700000000, 'published_ts': published_ts,
                'status': status, 'origin_id': origin_id, 'attempt': attempt,
                'topic': 'topic', 'qos': 0, 'retain': 0, 'rc': 0, 'payload': 'payload',
                'payload_encoding': 'text'}

    def test_resolve_tracker_config(self):
        database_dict, table = user.mqttmessagetracker.resolve_tracker_config(
            {'data_binding': 'tracker_binding'}, self.config_dict)

        self.assertEqual(database_dict['database_name'], 'tracker.sdb')
        self.assertEqual(table, 'mqtt_message_tracker')

        _, custom_table = user.mqttmessagetracker.resolve_tracker_config(
            {'data_binding': 'tracker_binding', 'table': 'custom_tracker'}, self.config_dict)

        self.assertEqual(custom_table, 'custom_tracker')

    def test_resolve_tracker_config_rejects_invalid_table(self):
        with self.assertRaises(user.mqttmessagetracker.TrackerConfigError):
            user.mqttmessagetracker.resolve_tracker_config(
                {'data_binding': 'tracker_binding', 'table': 'bad name'}, self.config_dict)

    def test_get_callbacks(self):
        plugin, _ = self._make_plugin()

        callbacks = plugin.get_callbacks()

        self.assertEqual(callbacks[0]['mqtt_publish']['timing'], 'delay')
        self.assertEqual(callbacks[0]['mqtt_publish']['callback'], plugin.mqtt_publish)
        self.assertEqual(callbacks[1]['on_mqtt_publish']['timing'], 'immediate')
        self.assertEqual(callbacks[1]['on_mqtt_publish']['callback'], plugin.on_mqtt_publish)
        self.assertEqual(callbacks[2]['on_mqtt_disconnect']['timing'], 'immediate')
        self.assertEqual(callbacks[2]['on_mqtt_disconnect']['callback'], plugin.on_mqtt_disconnect)
        self.assertEqual(len(callbacks), 3)

    def test_get_callbacks_includes_connect_when_republish_is_enabled(self):
        plugin, _ = self._make_plugin({'republish': {'on_startup': True}})

        callbacks = plugin.get_callbacks()

        self.assertEqual(callbacks[3]['on_mqtt_connect']['timing'], 'immediate')
        self.assertEqual(callbacks[3]['on_mqtt_connect']['callback'], plugin.on_mqtt_connect)

    def test_republish_options_default(self):
        plugin, _ = self._make_plugin({'republish': {'on_startup': True}})

        self.assertEqual(plugin.republish_options,
                         {'on_startup': True, 'on_reconnect': False,
                          'include_before_last_success': False})

    def test_republish_options_include_before_last_success(self):
        plugin, _ = self._make_plugin(
            {'republish': {'on_startup': True, 'include_before_last_success': True}})

        self.assertTrue(plugin.republish_options['include_before_last_success'])

    def test_republish_disabled_by_default(self):
        plugin, _ = self._make_plugin()

        self.assertIsNone(plugin.republish_options)

    def test_republish_disabled_when_the_section_has_no_trigger(self):
        plugin, _ = self._make_plugin({'republish': {}})

        self.assertIsNone(plugin.republish_options)

    def test_republish_disabled_when_both_triggers_are_false(self):
        plugin, _ = self._make_plugin({'republish': {'on_startup': False, 'on_reconnect': False}})

        self.assertIsNone(plugin.republish_options)

    def test_startup_republish_is_logged(self):
        plugin, logger_queue = self._make_plugin({'republish': {'on_startup': True}})

        plugin.on_mqtt_connect(mock.Mock(), None, 0, 0, None)

        self._wait_for_log(logger_queue, "Startup republish requested after the first connection.")
        self._wait_for_log(
            logger_queue, "No messages need to be republished after the connection was established.")

    def test_reconnect_republish_is_logged(self):
        plugin, logger_queue = self._make_plugin({'republish': {'on_reconnect': True}})
        client = mock.Mock()

        plugin.on_mqtt_connect(client, None, 0, 0, None)
        self._wait_for_log(logger_queue, "Skipping the startup republish, on_startup is false.")

        plugin.on_mqtt_connect(client, None, 0, 0, None)
        self._wait_for_log(logger_queue, "Republish requested after a reconnect.")

    def test_creates_missing_database(self):
        database_path = os.path.join(self.temp_dir.name, 'tracker.sdb')
        self.assertFalse(os.path.exists(database_path))

        plugin, _ = self._make_plugin()
        plugin.mqtt_publish(None, 1, 0, 'topic', 'payload', 0, False, 1)
        plugin.shutdown()

        self.assertTrue(os.path.exists(database_path))
        self.assertEqual(len(self._rows()), 1)

    def test_create_database_disabled(self):
        database_path = os.path.join(self.temp_dir.name, 'tracker.sdb')

        plugin, logger_queue = self._make_plugin({'create_database': False})
        plugin.mqtt_publish(None, 1, 0, 'topic', 'payload', 0, False, 1)
        plugin.shutdown()

        self.assertFalse(os.path.exists(database_path))
        log_messages = log_entries(logger_queue)
        self.assertTrue(any(entry['log_type'] == 'ERROR' for entry in log_messages))

    def test_tracks_sent_and_arrived(self):
        plugin, _ = self._make_plugin()

        plugin.mqtt_publish(None, 42, 0, 'topic/one', 'payload', 1, False, 123456)
        plugin.on_mqtt_publish(None, None, 42, None)
        plugin.shutdown()

        rows = self._rows()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(len(row['id']), 32)
        self.assertEqual(row['mid'], 42)
        self.assertEqual(row['dateTime'], 123456)
        self.assertIsNotNone(row['published_ts'])
        self.assertIsNotNone(row['arrived_ts'])
        self.assertEqual(row['status'], 'confirmed')
        self.assertIsNone(row['unconfirmed_ts'])
        self.assertEqual(row['topic'], 'topic/one')
        self.assertEqual(row['qos'], 1)
        self.assertEqual(row['retain'], 0)
        self.assertEqual(row['rc'], 0)
        self.assertEqual(row['payload'], 'payload')
        self.assertEqual(row['payload_encoding'], 'text')
        self.assertIsNone(row['origin_id'])
        self.assertIsNone(row['attempt'])
        self.assertIsNone(row['clientid'])

    def test_sent_until_arrival(self):
        plugin, _ = self._make_plugin()

        plugin.mqtt_publish(None, 42, 0, 'topic', 'payload', 0, False, 1)
        rows = self._wait_for_rows(1)

        self.assertEqual(rows[0]['status'], 'inflight')
        self.assertIsNone(rows[0]['arrived_ts'])
        self.assertIsNone(rows[0]['unconfirmed_ts'])

        plugin.on_mqtt_publish(None, None, 42, None)
        rows = self._wait_for(lambda rows: rows and rows[0]['status'] == 'confirmed')

        self.assertIsNotNone(rows[0]['arrived_ts'])

    def test_connection_loss_marks_inflight_rows_unconfirmed(self):
        plugin, logger_queue = self._make_plugin()

        plugin.mqtt_publish(None, 42, 0, 'topic', 'payload', 1, False, 1)
        self._wait_for_rows(1)

        plugin.on_mqtt_disconnect(None, None, 1, None)

        rows = self._wait_for(lambda rows: rows and rows[0]['status'] == 'unconfirmed')
        self.assertIsNone(rows[0]['arrived_ts'])
        self.assertIsNotNone(rows[0]['unconfirmed_ts'])
        self._wait_for_log(logger_queue, "the connection was lost")
        messages = log_texts(logger_queue)
        self.assertTrue(any(f"Row {rows[0]['id']} for topic is unconfirmed: "
                            "the connection was lost (mid 42)" in message
                            for message in messages))
        self.assertEqual(sum("is unconfirmed: the connection was lost" in message
                             for message in messages), 1)
        self.assertFalse(any(message.startswith("Marked ") for message in messages))

    def test_connection_loss_does_not_change_confirmed_rows(self):
        plugin, _ = self._make_plugin()

        plugin.mqtt_publish(None, 1, 0, 'topic', 'confirmed', 1, False, 1)
        plugin.on_mqtt_publish(None, None, 1, None)
        plugin.mqtt_publish(None, 2, 0, 'topic', 'inflight', 1, False, 2)
        self._wait_for(lambda rows: any(row['status'] == 'confirmed' for row in rows) and len(rows) == 2)

        plugin.on_mqtt_disconnect(None, None, 1, None)

        rows = self._wait_for(lambda rows: any(row['status'] == 'unconfirmed' for row in rows))
        by_payload = {row['payload']: row for row in rows}
        self.assertEqual(by_payload['confirmed']['status'], 'confirmed')
        self.assertEqual(by_payload['inflight']['status'], 'unconfirmed')

    def test_republish_after_connect(self):
        plugin, logger_queue = self._make_plugin({'republish': {'on_startup': True}},
                                                 mqtt_dict={'clientid': 'test-client'})

        plugin.mqtt_publish(None, 1, 0, 'topic', 'confirmed', 1, False, 1)
        plugin.on_mqtt_publish(None, None, 1, None)
        self._wait_for(lambda rows: len(rows) == 1 and rows[0]['status'] == 'confirmed')
        time.sleep(0.01)
        plugin.mqtt_publish(None, 2, 1, 'topic', 'failed', 1, False, 2)
        rows = self._wait_for_rows(2)
        failed = [row for row in rows if row['payload'] == 'failed'][0]

        client = publishing_client()
        plugin.on_mqtt_connect(client, None, 0, 0, None)

        rows = self._wait_for_rows(3)
        client.publish.assert_called_once_with('topic', 'failed', qos=1, retain=False)
        republished = [row for row in rows if row['origin_id'] == failed['id']][0]
        self.assertEqual(republished['attempt'], 1)
        self.assertEqual(republished['clientid'], 'test-client')
        self.assertEqual(republished['status'], 'inflight')
        self.assertEqual(republished['payload'], 'failed')

        self._wait_for_log(logger_queue, republished['id'])
        entries = log_entries(logger_queue)
        self.assertTrue(any(entry['log_type'] == 'INFO' and
                            'Republished 1 message(s) after the connection was established' in entry['msg_text'] and
                            f'0 failed (row {republished["id"]})' in entry['msg_text']
                            for entry in entries))
        self.assertFalse(any('awaiting confirmation' in entry['msg_text'] for entry in entries))
        self.assertFalse(any('Republishing ' in entry['msg_text'] for entry in entries))

        plugin.on_mqtt_publish(None, None, 11, None)
        rows = self._wait_for(lambda rows: any(row['id'] == republished['id'] and row['status'] == 'confirmed'
                                               for row in rows))
        by_id = {row['id']: row for row in rows}
        self.assertEqual(by_id[failed['id']]['status'], 'failed')
        self.assertEqual(by_id[republished['id']]['status'], 'confirmed')

    def test_republish_uses_the_last_success_as_the_boundary(self):
        plugin, _ = self._make_plugin({'republish': {'on_startup': True}})

        plugin.mqtt_publish(None, 1, 0, 'topic', 'confirmed-1', 1, False, 1)
        plugin.on_mqtt_publish(None, None, 1, None)
        self._wait_for(lambda rows: len(rows) == 1 and rows[0]['status'] == 'confirmed')
        time.sleep(0.01)
        plugin.mqtt_publish(None, 2, 1, 'topic', 'failed-before', 1, False, 2)
        self._wait_for_rows(2)
        time.sleep(0.01)
        plugin.mqtt_publish(None, 3, 0, 'topic', 'confirmed-2', 1, False, 3)
        plugin.on_mqtt_publish(None, None, 3, None)
        self._wait_for(lambda rows: any(row['payload'] == 'confirmed-2' and row['status'] == 'confirmed'
                                        for row in rows))
        time.sleep(0.01)
        plugin.mqtt_publish(None, 4, 1, 'topic', 'failed-after', 1, False, 4)
        self._wait_for_rows(4)

        client = publishing_client()
        plugin.on_mqtt_connect(client, None, 0, 0, None)

        rows = self._wait_for_rows(5)
        client.publish.assert_called_once_with('topic', 'failed-after', qos=1, retain=False)
        self.assertFalse(any(row['payload'] == 'failed-before' and row['origin_id'] for row in rows))

    def test_republish_includes_messages_before_the_last_success(self):
        plugin, _ = self._make_plugin(
            {'republish': {'on_startup': True, 'include_before_last_success': True}})

        plugin.mqtt_publish(None, 1, 0, 'topic', 'confirmed-1', 1, False, 1)
        plugin.on_mqtt_publish(None, None, 1, None)
        self._wait_for(lambda rows: len(rows) == 1 and rows[0]['status'] == 'confirmed')
        time.sleep(0.01)
        plugin.mqtt_publish(None, 2, 1, 'topic', 'failed-before', 1, False, 2)
        self._wait_for_rows(2)
        time.sleep(0.01)
        plugin.mqtt_publish(None, 3, 0, 'topic', 'confirmed-2', 1, False, 3)
        plugin.on_mqtt_publish(None, None, 3, None)
        self._wait_for(lambda rows: any(row['payload'] == 'confirmed-2' and row['status'] == 'confirmed'
                                        for row in rows))
        time.sleep(0.01)
        plugin.mqtt_publish(None, 4, 1, 'topic', 'failed-after', 1, False, 4)
        self._wait_for_rows(4)

        client = mock.Mock()
        client.publish.side_effect = [mock.Mock(mid=11, rc=0), mock.Mock(mid=12, rc=0)]
        plugin.on_mqtt_connect(client, None, 0, 0, None)

        rows = self._wait_for_rows(6)
        self.assertEqual([call[0][1] for call in client.publish.call_args_list],
                         ['failed-before', 'failed-after'])
        self.assertEqual(len([row for row in rows if row['origin_id']]), 2)

    def test_republish_on_reconnect_only(self):
        plugin, _ = self._make_plugin({'republish': {'on_reconnect': True}})

        plugin.mqtt_publish(None, 1, 1, 'topic', 'failed', 1, False, 1)
        self._wait_for_rows(1)

        client = publishing_client()
        plugin.on_mqtt_connect(client, None, 0, 0, None)
        time.sleep(0.05)
        client.publish.assert_not_called()

        plugin.on_mqtt_connect(client, None, 0, 0, None)

        self._wait_for_rows(2)
        client.publish.assert_called_once_with('topic', 'failed', qos=1, retain=False)

    def test_republish_stops_when_the_connection_is_lost(self):
        plugin, logger_queue = self._make_plugin({'republish': {'on_startup': True}})

        plugin.mqtt_publish(None, 1, 1, 'topic', 'failed', 1, False, 1)
        self._wait_for_rows(1)

        client = publishing_client(rc=mqtt.MQTT_ERR_NO_CONN)
        plugin.on_mqtt_connect(client, None, 0, 0, None)

        self._wait_for_log(logger_queue, "The connection was lost while republishing")
        self.assertEqual(len(self._rows()), 1)

    def test_failed_publish(self):
        plugin, _ = self._make_plugin()

        plugin.mqtt_publish(None, 5, 1, 'topic', 'payload', 1, False, 1)
        plugin.on_mqtt_publish(None, None, 5, None)
        plugin.shutdown()

        rows = self._rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'failed')
        self.assertEqual(rows[0]['rc'], 1)
        self.assertIsNone(rows[0]['arrived_ts'])
        self.assertIsNone(rows[0]['unconfirmed_ts'])

    def test_failed_publish_is_logged_with_its_row_id(self):
        plugin, logger_queue = self._make_plugin()

        plugin.mqtt_publish(None, 5, 1, 'topic', 'payload', 1, False, 1)
        plugin.shutdown()

        row = self._rows()[0]
        self._wait_for_log(logger_queue, row['id'])
        entries = log_entries(logger_queue)
        self.assertTrue(any(entry['log_type'] == 'INFO' and
                            'Stored the failed publish of topic' in entry['msg_text'] and
                            f"as row {row['id']} (rc 1, mid 5)" in entry['msg_text']
                            for entry in entries))

    def test_failed_republish_is_logged_with_its_row_id(self):
        plugin, logger_queue = self._make_plugin({'republish': {'on_startup': True}})

        plugin.mqtt_publish(None, 1, 1, 'topic', 'failed', 1, False, 1)
        self._wait_for_rows(1)

        client = publishing_client(rc=1)
        plugin.on_mqtt_connect(client, None, 0, 0, None)

        rows = self._wait_for_rows(2)
        republish = [row for row in rows if row['origin_id']][0]
        self._wait_for_log(logger_queue, republish['id'])
        entries = log_entries(logger_queue)
        self.assertTrue(any(entry['log_type'] == 'ERROR' and
                            'Failed to republish topic' in entry['msg_text'] and
                            f"rc 1; stored as row {republish['id']} (mid 11)" in entry['msg_text']
                            for entry in entries))

    def test_shutdown_logs_that_it_is_shutting_down(self):
        plugin, logger_queue = self._make_plugin()
        plugin.shutdown()

        self._wait_for_log(logger_queue, "Shutting down.")
        self._wait_for_log(logger_queue, "Message tracker is shut down.")

    def test_shutdown_logs_when_the_thread_does_not_stop(self):
        plugin, logger_queue = self._make_plugin()
        tracker = plugin.tracker
        tracker.shutdown_timeout = 3

        with mock.patch.object(tracker, 'join'), mock.patch.object(tracker, 'is_alive', return_value=True):
            tracker.shutdown()

        self._wait_for_log(logger_queue, "Message tracker did not shut down within 3 seconds.")

    def test_shutdown_marks_unreported_rows_unconfirmed(self):
        plugin, logger_queue = self._make_plugin()

        start = time.time()
        plugin.mqtt_publish(None, 42, 0, 'topic', 'payload', 1, False, 1)
        plugin.shutdown()
        end = time.time()

        rows = self._rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'unconfirmed')
        self.assertIsNone(rows[0]['arrived_ts'])
        self.assertGreaterEqual(rows[0]['unconfirmed_ts'], start)
        self.assertLessEqual(rows[0]['unconfirmed_ts'], end)
        messages = log_texts(logger_queue)
        self.assertTrue(any(f"Row {rows[0]['id']} for topic is unconfirmed: "
                            "no arrival was reported (mid 42)" in message
                            for message in messages))

    def test_mid_reuse_marks_previous_row_unconfirmed(self):
        plugin, logger_queue = self._make_plugin()

        plugin.mqtt_publish(None, 42, 0, 'first', 'payload-one', 0, False, 1)
        plugin.mqtt_publish(None, 42, 0, 'second', 'payload-two', 0, False, 2)

        rows = self._wait_for_rows(2)
        by_payload = {row['payload']: row for row in rows}
        self.assertEqual(by_payload['payload-one']['status'], 'unconfirmed')
        self.assertIsNotNone(by_payload['payload-one']['unconfirmed_ts'])
        self.assertEqual(by_payload['payload-two']['status'], 'inflight')
        self._wait_for_log(logger_queue, "paho reused the message id")
        messages = log_texts(logger_queue)
        self.assertTrue(any(f"Row {by_payload['payload-one']['id']} for first is unconfirmed: "
                            "paho reused the message id (mid 42)" in message
                            for message in messages))

        reuse_ts = by_payload['payload-one']['unconfirmed_ts']
        plugin.shutdown()

        by_payload = {row['payload']: row for row in self._rows()}
        self.assertEqual(by_payload['payload-one']['unconfirmed_ts'], reuse_ts)
        self.assertEqual(by_payload['payload-two']['status'], 'unconfirmed')
        self.assertGreaterEqual(by_payload['payload-two']['unconfirmed_ts'], reuse_ts)

    def test_startup_marks_leftover_rows_unconfirmed(self):
        plugin, _ = self._make_plugin()
        plugin.mqtt_publish(None, 1, 0, 'topic', 'payload', 0, False, 1)
        plugin.on_mqtt_publish(None, None, 1, None)
        plugin.shutdown()

        self._insert_sent_row(2, 'leftover')

        # A new tracker marks the rows the previous run left waiting for an arrival.
        _, logger_queue = self._make_plugin()

        rows = self._wait_for(lambda rows: all(row['status'] != 'inflight' for row in rows))
        self.assertEqual(len(rows), 2)
        leftover = [row for row in rows if row['payload'] == 'leftover'][0]
        self.assertEqual(leftover['status'], 'unconfirmed')
        self.assertIsNotNone(leftover['unconfirmed_ts'])
        self.assertIsNone(leftover['arrived_ts'])
        self._wait_for_log(logger_queue, "it was left in flight by a previous run")
        messages = log_texts(logger_queue)
        self.assertTrue(any(f"Row {leftover['id']} for topic is unconfirmed: "
                            "it was left in flight by a previous run (mid 2)" in message
                            for message in messages))
        self.assertEqual(sum("is unconfirmed: it was left in flight by a previous run" in message
                             for message in messages), 1)
        self.assertFalse(any(message.startswith("Marked ") for message in messages))

    def test_arrival_before_send(self):
        plugin, _ = self._make_plugin()

        plugin.on_mqtt_publish(None, None, 7, None)
        plugin.mqtt_publish(None, 7, 0, 'topic/two', 'payload', 0, True, 1)
        plugin.shutdown()

        rows = self._rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['status'], 'confirmed')
        self.assertIsNotNone(rows[0]['arrived_ts'])
        self.assertIsNone(rows[0]['unconfirmed_ts'])

    def test_unknown_arrival_is_ignored(self):
        plugin, _ = self._make_plugin()

        plugin.on_mqtt_publish(None, None, 99, None)
        plugin.shutdown()

        self.assertEqual(self._rows(), [])

    def test_payload_types(self):
        plugin, _ = self._make_plugin()

        plugin.mqtt_publish(None, 1, 0, 'a', bytearray(b'abc'), 0, False, 1)
        plugin.mqtt_publish(None, 2, 0, 'b', 12.5, 0, False, 2)
        plugin.mqtt_publish(None, 3, 0, 'c', None, 0, False, 3)
        plugin.shutdown()

        rows = self._rows()
        self.assertEqual([row['payload'] for row in rows], ['616263', '12.5', None])
        self.assertEqual([row['payload_encoding'] for row in rows], ['hex', 'text', None])

    def test_custom_table(self):
        plugin, _ = self._make_plugin({'table': 'custom_tracker'})

        plugin.mqtt_publish(None, 1, 0, 'topic', 'payload', 0, False, 1)
        plugin.shutdown()

        self.assertEqual(len(self._rows('custom_tracker')), 1)

    def test_prunes_old_rows(self):
        plugin, _ = self._make_plugin({'confirmed_retention': 1, 'prune_interval': 1})

        plugin.mqtt_publish(None, 1, 0, 'old', 'payload', 0, False, 1)
        self._wait_for_rows(1)
        plugin.on_mqtt_publish(None, None, 1, None)
        self._wait_for(lambda rows: rows[0]['status'] == 'confirmed')

        time.sleep(1.1)
        plugin.mqtt_publish(None, 2, 0, 'new', 'payload', 0, False, 2)
        plugin.on_mqtt_publish(None, None, 2, None)
        plugin.shutdown()

        rows = self._rows()
        self.assertEqual([row['mid'] for row in rows], [2])

    def test_topic_retentions(self):
        plugin, _ = self._make_plugin(
            {'confirmed_retention': 60, 'error_retention': 90},
            topics={'default': {},
                    'custom': {'confirmed_retention': 120, 'error_retention': 180}})

        self.assertEqual(plugin.tracked_topics, {'default', 'custom'})
        self.assertEqual(plugin.topic_confirmed_retentions, {'default': 60, 'custom': 120})
        self.assertEqual(plugin.topic_error_retentions, {'default': 90, 'custom': 180})

    def test_prune_deletes_a_confirmed_chain_with_its_failed_original(self):
        plugin, _ = self._make_plugin({'confirmed_retention': 100, 'error_retention': 0})
        now = time.time()
        original = self._chain_row('a' * 32, now - 5000, 'failed')
        republish = self._chain_row('b' * 32, now - 5000, 'confirmed',
                                    origin_id=original['id'], attempt=1)
        self._insert_row(original)
        self._insert_row(republish)

        self._prune(plugin, now)

        self.assertEqual(self._rows(), [])

    def test_error_retention_does_not_prune_a_confirmed_chain(self):
        plugin, _ = self._make_plugin({'confirmed_retention': 100000, 'error_retention': 100})
        now = time.time()
        original = self._chain_row('a' * 32, now - 5000, 'failed')
        republish = self._chain_row('b' * 32, now - 10, 'confirmed',
                                    origin_id=original['id'], attempt=1)
        self._insert_row(original)
        self._insert_row(republish)

        self._prune(plugin, now)

        self.assertEqual(len(self._rows()), 2)

    def test_prune_uses_the_last_attempt_of_an_unresolved_chain(self):
        plugin, _ = self._make_plugin({'error_retention': 1000})
        now = time.time()
        recent_original = self._chain_row('a' * 32, now - 5000, 'failed')
        recent_republish = self._chain_row('b' * 32, now - 10, 'failed',
                                           origin_id=recent_original['id'], attempt=1)
        old_original = self._chain_row('c' * 32, now - 5000, 'failed')
        old_republish = self._chain_row('d' * 32, now - 5000, 'failed',
                                        origin_id=old_original['id'], attempt=1)
        for row in (recent_original, recent_republish, old_original, old_republish):
            self._insert_row(row)

        self._prune(plugin, now)

        self.assertEqual([row['id'] for row in self._rows()],
                         [recent_original['id'], recent_republish['id']])

    def test_qos_zero_topic_is_not_tracked(self):
        plugin, logger_queue = self._make_plugin(
            topics={'qos0': {}, 'qos1': {}},
            publish_topics={'qos0': {'qos': 0}, 'qos1': {'qos': 1}})

        self.assertEqual(plugin.tracked_topics, {'qos1'})
        messages = log_texts(logger_queue)
        self.assertTrue(any('qos0' in message and 'qos 0' in message for message in messages))

    def test_qos_zero_individual_topic_is_not_tracked(self):
        plugin, logger_queue = self._make_plugin(
            topics={'weather/outTemp_F': {}},
            publish_topics={'weather': {'qos': 0, 'type': 'individual'}})

        self.assertEqual(plugin.tracked_topics, set())
        messages = log_texts(logger_queue)
        self.assertTrue(any('weather/outTemp_F' in message and 'qos 0' in message for message in messages))

    def test_qos_one_individual_topic_is_tracked(self):
        plugin, _ = self._make_plugin(
            topics={'weather/outTemp_F': {}},
            publish_topics={'weather': {'qos': 1, 'type': 'individual'}})

        self.assertEqual(plugin.tracked_topics, {'weather/outTemp_F'})

    def test_only_qos_zero_topics_disables_the_tracker(self):
        plugin, _ = self._make_plugin(topics=['qos0'], publish_topics={'qos0': {'qos': 0}})

        self.assertFalse(plugin.enabled)
        self.assertIsNone(plugin.tracker)

    def test_only_configured_topics_are_tracked(self):
        plugin, _ = self._make_plugin(topics=['tracked'])

        plugin.mqtt_publish(None, 1, 0, 'tracked', 'payload', 0, False, 1)
        plugin.mqtt_publish(None, 2, 0, 'other', 'payload', 0, False, 2)
        plugin.shutdown()

        self.assertEqual([row['topic'] for row in self._rows()], ['tracked'])

    def test_disabled_topic_is_not_tracked(self):
        plugin, _ = self._make_plugin(topics={'tracked': {}, 'off': {'enable': False}})

        plugin.mqtt_publish(None, 1, 0, 'tracked', 'payload', 0, False, 1)
        plugin.mqtt_publish(None, 2, 0, 'off', 'payload', 0, False, 2)
        plugin.shutdown()

        self.assertEqual([row['topic'] for row in self._rows()], ['tracked'])

    def test_per_topic_retention(self):
        plugin, _ = self._make_plugin({'confirmed_retention': 3600, 'prune_interval': 1},
                                      topics={'short': {'confirmed_retention': 1}, 'long': {}})

        plugin.mqtt_publish(None, 1, 0, 'short', 'payload', 0, False, 1)
        plugin.mqtt_publish(None, 2, 0, 'long', 'payload', 0, False, 2)
        self._wait_for_rows(2)
        plugin.on_mqtt_publish(None, None, 1, None)
        plugin.on_mqtt_publish(None, None, 2, None)
        self._wait_for(lambda rows: all(row['status'] == 'confirmed' for row in rows))

        time.sleep(1.1)
        plugin.mqtt_publish(None, 3, 0, 'long', 'payload', 0, False, 3)
        plugin.on_mqtt_publish(None, None, 3, None)
        plugin.shutdown()

        self.assertEqual([row['topic'] for row in self._rows()], ['long', 'long'])

    def test_missing_topics_disables_plugin(self):
        plugin, logger_queue = self._make_plugin(topics=None)

        self.assertEqual(plugin.get_callbacks(), [])
        log_messages = log_entries(logger_queue)
        self.assertTrue(any(entry['log_type'] == 'ERROR' and 'topics' in entry['msg_text']
                            for entry in log_messages))

    def test_no_enabled_topics_disables_plugin(self):
        plugin, logger_queue = self._make_plugin(topics={'off': {'enable': False}})

        self.assertEqual(plugin.get_callbacks(), [])
        log_messages = log_entries(logger_queue)
        self.assertTrue(any(entry['log_type'] == 'ERROR' for entry in log_messages))

    def test_error_rows_are_pruned_by_error_retention(self):
        plugin, logger_queue = self._make_plugin({'error_retention': 1, 'prune_interval': 1})
        plugin.mqtt_publish(None, 1, 0, 'topic', 'payload', 0, False, 1)
        plugin.shutdown()

        self._prune(plugin, time.time() + 10)

        self.assertEqual(self._rows(), [])
        log_messages = log_entries(logger_queue)
        self.assertFalse(any('Unable to prune' in entry['msg_text'] for entry in log_messages))

    def test_per_topic_error_retention_prunes_unconfirmed_rows(self):
        plugin, _ = self._make_plugin(
            {'error_retention': 3600, 'prune_interval': 3600},
            topics={'short': {'error_retention': 1}, 'long': {}})
        plugin.mqtt_publish(None, 1, 0, 'short', 'payload', 0, False, 1)
        plugin.mqtt_publish(None, 2, 0, 'long', 'payload', 0, False, 2)
        plugin.shutdown()

        self._prune(plugin, time.time() + 10)

        self.assertEqual([row['topic'] for row in self._rows()], ['long'])

    def test_sent_rows_are_not_pruned(self):
        plugin, _ = self._make_plugin({'confirmed_retention': 1, 'error_retention': 1,
                                       'prune_interval': 3600})
        plugin.mqtt_publish(None, 1, 0, 'topic', 'payload', 0, False, 1)
        rows = self._wait_for_rows(1)
        self.assertEqual(rows[0]['status'], 'inflight')

        self._prune(plugin, time.time() + 10)

        self.assertEqual(len(self._rows()), 1)
        plugin.shutdown()

    def test_other_rows_are_pruned(self):
        plugin, _ = self._make_plugin({'error_retention': 1, 'prune_interval': 1})
        plugin.mqtt_publish(None, 1, 1, 'topic', 'payload', 0, False, 1)  # a failed publish
        plugin.shutdown()

        self._prune(plugin, time.time() + 10)

        self.assertEqual(self._rows(), [])

    def test_invalid_table_name_disables_plugin(self):
        plugin, logger_queue = self._make_plugin({'table': 'bad name'})

        self.assertEqual(plugin.get_callbacks(), [])
        log_messages = log_entries(logger_queue)
        self.assertTrue(any(entry['log_type'] == 'ERROR' for entry in log_messages))

    def test_unknown_binding_disables_plugin(self):
        plugin, logger_queue = self._make_plugin({'data_binding': 'missing'})

        self.assertEqual(plugin.get_callbacks(), [])
        log_messages = log_entries(logger_queue)
        self.assertTrue(any(entry['log_type'] == 'ERROR' for entry in log_messages))

    def test_missing_binding_disables_plugin(self):
        plugin, logger_queue = self._make_plugin(set_binding=False)

        self.assertEqual(plugin.get_callbacks(), [])
        log_messages = log_entries(logger_queue)
        self.assertTrue(any(entry['log_type'] == 'ERROR' and 'data_binding' in entry['msg_text']
                            for entry in log_messages))

    def test_disabled_plugin_has_no_callbacks(self):
        plugin, _ = self._make_plugin({'enable': False})

        self.assertEqual(plugin.get_callbacks(), [])
        self.assertIsNone(plugin.tracker)

class TestMQTTMessageTrackerConfiguration(unittest.TestCase):
    @staticmethod
    def _validate(section):
        """ Run the structural validator over an MQTTMessageTracker section. """
        configuration = user.mqttmessagetracker.MQTTMessageTrackerConfiguration()
        error_msgs = []
        warn_msgs = []
        configuration.validate('MQTTMessageTracker',
                               "",
                               section,
                               section_configspec=configuration.config_spec['MQTTMessageTracker'],
                               section_deprecated_options=user.mqttmessagetracker.MQTTMessageTrackerConfiguration.deprecated_options,
                               error_msgs=error_msgs,
                               warn_msgs=warn_msgs)
        return error_msgs, warn_msgs

    def test_the_plugin_configuration_is_its_validator(self):
        self.assertIs(user.mqttmessagetracker.MQTTMessageTracker.configuration,
                      user.mqttmessagetracker.MQTTMessageTrackerConfiguration)

    def test_a_valid_configuration_has_no_messages(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'plugin': 'user.mqttmessagetracker.MQTTMessageTracker',
            'enable': 'true',
            'data_binding': 'message_tracker_binding',
            'create_database': 'true',
            'table': 'mqtt_message_tracker',
            'confirmed_retention': '604800',
            'error_retention': '0',
            'prune_interval': '3600',
            'queue_size': '10000',
            'batch_size': '100',
            'pending_ttl': '60',
            'shutdown_timeout': '10',
            'republish': {
                'on_startup': 'true',
                'on_reconnect': 'true',
                'include_before_last_success': 'false',
            },
            'topics': {
                'weather/outTemp_F': {
                    'enable': 'true',
                    'confirmed_retention': '86400',
                    'error_retention': '0',
                },
            },
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, [])

    def test_the_optional_sections_and_options_may_be_omitted(self):
        error_msgs, warn_msgs = self._validate(configobj.ConfigObj({
            'data_binding': 'message_tracker_binding',
            'topics': {'weather/outTemp_F': {}},
        }))

        self.assertEqual(error_msgs, [])
        self.assertEqual(warn_msgs, [])

    def test_unknown_top_level_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({'nosuchoption': '1'}))

        self.assertEqual(error_msgs, ['Unknown option, MQTTMessageTracker-nosuchoption.'])

    def test_unknown_republish_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'republish': {'bogus': '1'},
        }))

        self.assertEqual(error_msgs, ['Unknown option, MQTTMessageTracker-republish-bogus.'])

    def test_unknown_topic_option(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'topics': {'weather/outTemp_F': {'bogus': '2'}},
        }))

        self.assertEqual(error_msgs, ['Unknown option, MQTTMessageTracker-topics-weather/outTemp_F-bogus.'])

    def test_the_placeholder_topic_is_required(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'topics': {'REPLACE_ME': {}},
        }))

        self.assertEqual(error_msgs, ['A value is required for MQTTMessageTracker-topics-REPLACE_ME.'])

    def test_data_binding_is_required(self):
        error_msgs, _ = self._validate(configobj.ConfigObj({
            'data_binding': 'REPLACE_ME',
        }))

        self.assertEqual(error_msgs, ['A value is required for MQTTMessageTracker-data_binding.'])

if __name__ == '__main__':
    helpers.run_tests()
