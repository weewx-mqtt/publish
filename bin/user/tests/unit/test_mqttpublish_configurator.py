#    Copyright (c) 2026 Rich Bell <bellrichm@gmail.com>
#
#    See the file LICENSE.txt for your full rights.
#

# pylint: disable=missing-module-docstring, missing-class-docstring, missing-function-docstring
# pylint: disable=invalid-name

import argparse
import configobj
import contextlib
import io
import os
import tempfile
import unittest

import mock

import helpers
import user.mqttpublish


CLEAN_SECTION = '[MQTTPublish]\n    enable = false\n'


def parse_args_expect_error(test_case, argv, expected_stderr):
    """ Parse argv and assert the expected argparse failure. """
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        with test_case.assertRaises(SystemExit) as error:
            user.mqttpublish.build_parser().parse_args(argv)

    test_case.assertEqual(error.exception.code, 2)
    test_case.assertIn(expected_stderr, stderr.getvalue())


class TestBuildParser(unittest.TestCase):
    def test_configure_uses_the_publish_flag_name(self):
        options = user.mqttpublish.build_parser().parse_args(
            ['configure', '--config', 'weewx.conf', '--validate'])

        self.assertEqual(options.command, 'configure')
        self.assertEqual(options.conf, 'weewx.conf')

    def test_configure_does_not_accept_an_unknown_flag(self):
        parse_args_expect_error(self, ['configure', '--file', 'weewx.conf'],
                                'unrecognized arguments: --file')

    def test_configure_accepts_enable(self):
        options = user.mqttpublish.build_parser().parse_args(
            ['configure', '--config', 'weewx.conf', '--enable', 'true'])

        self.assertEqual(options.enable, 'true')

    def test_configure_create_example_needs_no_config(self):
        options = user.mqttpublish.build_parser().parse_args(
            ['configure', '--create-example', 'example.conf'])

        self.assertIsNone(options.conf)

    def test_a_command_is_required(self):
        parse_args_expect_error(self, [], 'the following arguments are required: command')

    def test_an_unknown_command_is_an_error(self):
        parse_args_expect_error(self, ['bogus'], 'invalid choice:')

    def test_version(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            with self.assertRaises(SystemExit) as error:
                user.mqttpublish.build_parser().parse_args(['--version'])

        self.assertEqual(error.exception.code, 0)
        self.assertIn(user.mqttpublish.VERSION, stdout.getvalue())

    def test_simulate_command(self):
        options = user.mqttpublish.build_parser().parse_args(
            ['simulate', '--messages', 'packets.json', 'weewx.conf'])

        self.assertEqual(options.command, 'simulate')
        self.assertEqual(options.message_file, 'packets.json')
        self.assertEqual(options.config_file, 'weewx.conf')
        self.assertEqual(options.max_loops, 5)

    def test_simulate_requires_messages(self):
        parse_args_expect_error(self, ['simulate', 'weewx.conf'],
                                'the following arguments are required: --messages')


class TestConfiguratorInput(unittest.TestCase):
    def _error_message(self, options):
        parser = mock.Mock()
        parser.error = mock.Mock(side_effect=Exception('done'))

        with self.assertRaises(Exception):
            user.mqttpublish.Configurator(parser, options)

        return parser.error.call_args[0][0]

    def test_validate_requires_the_config(self):
        options = argparse.Namespace(validate=True, create_example=None, print_configspec=None, conf=None)

        self.assertEqual(self._error_message(options), "'--config' is required for this action.")

    def test_enable_requires_the_config(self):
        options = argparse.Namespace(validate=None, create_example=None, print_configspec=None, enable='true', conf=None)

        self.assertEqual(self._error_message(options), "'--config' is required for this action.")

    def test_create_example_does_not_require_the_config(self):
        options = argparse.Namespace(validate=None, create_example='example.conf',
                                     print_configspec=None, conf=None)
        parser = mock.Mock()

        _ = user.mqttpublish.Configurator(parser, options)

        parser.error.assert_not_called()

    def test_print_configspec_does_not_require_the_config(self):
        options = argparse.Namespace(validate=None, create_example=None,
                                     print_configspec='spec.conf', conf=None)
        parser = mock.Mock()

        _ = user.mqttpublish.Configurator(parser, options)

        parser.error.assert_not_called()


class ValidationHelpers(unittest.TestCase):
    """ Shared temp-file and validate helpers for the configurator tests. """

    # pylint: disable=consider-using-with

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.parser = user.mqttpublish.build_parser()

    def _write(self, name, contents):
        path = os.path.join(self.tmp_dir.name, name)
        with open(path, 'w', encoding='utf-8') as file_object:
            file_object.write(contents)
        return path

    def _validate(self, contents):
        options = self.parser.parse_args(
            ['configure', '--config', self._write('weewx.conf', contents), '--validate'])
        out = io.StringIO()
        err = io.StringIO()

        configurator = user.mqttpublish.Configurator(self.parser, options)
        return configurator.run(out=out, err=err), out.getvalue(), err.getvalue()


class TestValidate(ValidationHelpers):
    def test_clean_section(self):
        return_code, out, err = self._validate(CLEAN_SECTION)

        self.assertEqual(return_code, 0)
        self.assertEqual(out, '')
        self.assertEqual(err, '')

    def test_unknown_option(self):
        return_code, out, _ = self._validate('[MQTTPublish]\n    bogus = 1\n')

        self.assertEqual(return_code, 1)
        self.assertIn('Unknown option, MQTTPublish-bogus.', out)

    def test_sentinel_value(self):
        return_code, out, _ = self._validate('[MQTTPublish]\n    host = REPLACE_ME\n')

        self.assertEqual(return_code, 1)
        self.assertIn('A value is required for MQTTPublish-host.', out)

    def test_username_only_authentication_is_valid(self):
        return_code, out, err = self._validate(
            '[MQTTPublish]\n    enable = false\n'
            '    username = api-key\n'
            '    send_username_without_password = true\n')

        self.assertEqual(return_code, 0)
        self.assertEqual(out, '')
        self.assertEqual(err, '')

    def test_username_only_requires_a_nonempty_username(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    enable = false\n'
            '    send_username_without_password = true\n')

        self.assertEqual(return_code, 1)
        self.assertIn('Username-only authentication requires a non-empty username.', out)

    def test_username_only_rejects_a_password_without_echoing_it(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    enable = false\n'
            '    username = api-key\n'
            '    password = secret\n'
            '    send_username_without_password = true\n')

        self.assertEqual(return_code, 1)
        self.assertIn('Username-only authentication cannot use a password.', out)
        self.assertNotIn('secret', out)

    def test_username_only_rejects_an_invalid_flag(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    enable = false\n'
            '    send_username_without_password = maybe\n')

        self.assertEqual(return_code, 1)
        self.assertIn("Invalid 'send_username_without_password' option; expected a boolean.", out)

    def test_deprecated_option_is_a_warning(self):
        return_code, out, err = self._validate('[MQTTPublish]\n    binding = loop\n')

        self.assertEqual(return_code, 0)
        self.assertEqual(out, '')
        self.assertIn("'binding' is deprecated", err)

    def test_deprecated_section_is_an_error(self):
        return_code, out, _ = self._validate('[MQTTPublish]\n    [[lwt]]\n        topic = x\n')

        self.assertEqual(return_code, 1)
        self.assertIn("'[[lwt]]' is deprecated", out)

    def test_missing_section(self):
        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as error:
                self._validate('[OtherSection]\n    keep = me\n')

        self.assertEqual(error.exception.code, 2)
        self.assertIn("Section 'MQTTPublish' not found", stderr.getvalue())

    def test_top_level_fragment(self):
        options = self.parser.parse_args(
            ['configure', '--config', self._write('fragment.conf', '[fragment]\n    enable = false\n'),
             '--top-level', '--validate'])

        configurator = user.mqttpublish.Configurator(self.parser, options)

        self.assertEqual(configurator.run(out=io.StringIO()), 0)


class TestPluginValidation(ValidationHelpers):
    PLUGIN_SECTION = '''
[MQTTArchiveValues]
    plugin = user.mqttarchivevalues.MQTTArchiveValues
    enable = true
    [[topics]]
        [[[weather]]]
'''

    def test_a_valid_plugin_configuration(self):
        return_code, out, err = self._validate('[MQTTPublish]\n    plugins = MQTTArchiveValues\n' + self.PLUGIN_SECTION)

        self.assertEqual(return_code, 0)
        self.assertEqual(out, '')
        self.assertEqual(err, '')

    def test_plugin_section_is_missing(self):
        return_code, out, _ = self._validate('[MQTTPublish]\n    plugins = MQTTArchiveValues\n')

        self.assertEqual(return_code, 1)
        self.assertIn('MQTTArchiveValues is missing its configuration section.', out)

    def test_plugin_option_is_missing(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    plugins = MQTTArchiveValues\n\n[MQTTArchiveValues]\n    enable = true\n')

        self.assertEqual(return_code, 1)
        self.assertIn("MQTTArchiveValues is missing the 'plugin' or 'module' option.", out)

    def test_plugin_module_cannot_be_loaded(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    plugins = MQTTArchiveValues\n\n'
            '[MQTTArchiveValues]\n    plugin = user.nosuchmodule.NoSuchPlugin\n')

        self.assertEqual(return_code, 1)
        self.assertIn("Unable to load the plugin 'user.nosuchmodule.NoSuchPlugin'", out)

    def test_plugin_class_cannot_be_loaded(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    plugins = MQTTArchiveValues\n\n'
            '[MQTTArchiveValues]\n    plugin = user.mqttarchivevalues.NoSuchPlugin\n')

        self.assertEqual(return_code, 1)
        self.assertIn("Unable to load the plugin 'user.mqttarchivevalues.NoSuchPlugin'", out)

    def test_plugin_path_is_malformed(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    plugins = MQTTArchiveValues\n\n'
            '[MQTTArchiveValues]\n    plugin = not_a_path\n')

        self.assertEqual(return_code, 1)
        self.assertIn("Unable to load the plugin 'not_a_path'", out)

    def test_the_plugin_validator_runs_even_when_the_service_is_disabled(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    enable = false\n    plugins = MQTTArchiveValues\n\n'
            '[MQTTArchiveValues]\n    plugin = user.mqttarchivevalues.MQTTArchiveValues\n    bogus = 1\n')

        self.assertEqual(return_code, 1)
        self.assertIn('Unknown option, MQTTArchiveValues-bogus.', out)

    def test_a_plugin_without_a_validator_is_presence_only(self):
        return_code, out, err = self._validate(
            '[MQTTPublish]\n    plugins = NoValidatorPlugin\n\n'
            '[NoValidatorPlugin]\n    plugin = user.mqttpublish.MQTTPublish\n    bogus = 1\n')

        self.assertEqual(return_code, 0)
        self.assertEqual(out, '')
        self.assertEqual(err, '')

    def test_a_plugin_validator_validates_nested_sections(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    plugins = MQTTAggregateValues\n\n'
            '[MQTTAggregateValues]\n'
            '    plugin = user.mqttaggregatevalues.MQTTAggregateValues\n'
            '    [[topics]]\n'
            '        [[[weather]]]\n'
            '            [[[[rainSumDay]]]]\n'
            '                observation = rain\n'
            '                aggregation = sum\n'
            '                period = day\n'
            '                bogus = 1\n')

        self.assertEqual(return_code, 1)
        self.assertIn('Unknown option, MQTTAggregateValues-topics-weather-rainSumDay-bogus.', out)

    def test_the_deprecated_plugins_mapping_is_an_error(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    [[plugins]]\n        [[[MQTTArchiveValues]]]\n'
            '            module = user.mqttarchivevalues\n')

        self.assertEqual(return_code, 1)
        self.assertIn("'[[plugins]]' is deprecated", out)

    def test_the_legacy_module_form_resolves_the_plugin(self):
        return_code, out, _ = self._validate(
            '[MQTTPublish]\n    plugins = MQTTArchiveValues\n\n'
            '[MQTTArchiveValues]\n    module = user.mqttarchivevalues\n    bogus = 1\n')

        self.assertEqual(return_code, 1)
        self.assertIn('Unknown option, MQTTArchiveValues-bogus.', out)

    def test_top_level_skips_the_plugin_checks(self):
        options = self.parser.parse_args(
            ['configure', '--config', self._write('fragment.conf', '[fragment]\n    plugins = MQTTArchiveValues\n'),
             '--top-level', '--validate'])

        configurator = user.mqttpublish.Configurator(self.parser, options)

        self.assertEqual(configurator.run(out=io.StringIO()), 0)


class TestActions(unittest.TestCase):
    # pylint: disable=consider-using-with

    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.parser = user.mqttpublish.build_parser()

    def _path(self, name):
        return os.path.join(self.tmp_dir.name, name)

    def test_create_example_generates_from_the_spec(self):
        options = self.parser.parse_args(['configure', '--create-example', self._path('example.conf')])

        self.assertEqual(user.mqttpublish.Configurator(self.parser, options).run(), 0)

        example = configobj.ConfigObj(self._path('example.conf'), encoding='utf-8')
        self.assertIn('MQTTPublish', example)
        self.assertIn('tls', example['MQTTPublish'])
        self.assertIn('topics', example['MQTTPublish'])
        with open(self._path('example.conf'), encoding='utf-8') as file_object:
            contents = file_object.read()
        self.assertIn('# This is an example configuration for MQTTPublish', contents)
        self.assertIn('# Whether the service is enabled or not.', contents)

    def test_print_configspec_writes_the_spec(self):
        options = self.parser.parse_args(['configure', '--print-configspec', self._path('spec.conf')])

        self.assertEqual(user.mqttpublish.Configurator(self.parser, options).run(), 0)

        with open(self._path('spec.conf'), encoding='utf-8') as file_object:
            contents = file_object.read()
        self.assertIn('REPLACE_ME', contents)
        self.assertNotIn('This is an example configuration', contents)

    def test_export_writes_only_the_section(self):
        conf_path = self._path('weewx.conf')
        with open(conf_path, 'w', encoding='utf-8') as file_object:
            file_object.write(CLEAN_SECTION + '\n[OtherSection]\n    keep = me\n')
        options = self.parser.parse_args(
            ['configure', '--config', conf_path, '--export', self._path('exported.conf')])

        self.assertEqual(user.mqttpublish.Configurator(self.parser, options).run(), 0)

        exported = configobj.ConfigObj(self._path('exported.conf'), encoding='utf-8')
        self.assertEqual(exported.sections, ['MQTTPublish'])

    def test_enable_writes_the_section(self):
        conf_path = self._path('weewx.conf')
        with open(conf_path, 'w', encoding='utf-8') as file_object:
            file_object.write(CLEAN_SECTION)
        options = self.parser.parse_args(
            ['configure', '--config', conf_path, '--enable', 'true', '--no-backup'])

        self.assertEqual(user.mqttpublish.Configurator(self.parser, options).run(), 0)

        written = configobj.ConfigObj(conf_path, encoding='utf-8')
        self.assertTrue(written['MQTTPublish']['enable'])


class TestRun(unittest.TestCase):
    # pylint: disable=consider-using-with

    def test_configure_dispatches_to_the_configurator(self):
        tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(tmp_dir.cleanup)
        conf_path = os.path.join(tmp_dir.name, 'weewx.conf')
        with open(conf_path, 'w', encoding='utf-8') as file_object:
            file_object.write(CLEAN_SECTION)
        options = user.mqttpublish.build_parser().parse_args(
            ['configure', '--config', conf_path, '--validate'])

        self.assertEqual(user.mqttpublish.run(options, out=io.StringIO(), err=io.StringIO()), 0)

    def test_simulate_dispatches_to_the_simulator(self):
        options = user.mqttpublish.build_parser().parse_args(
            ['simulate', '--messages', 'packets.json', 'weewx.conf'])

        with mock.patch('user.mqttpublish._run_simulate', return_value=3) as run_simulate:
            self.assertEqual(user.mqttpublish.run(options), 3)

        run_simulate.assert_called_once_with(options)

    def test_main_runs_the_selected_command(self):
        with mock.patch('user.mqttpublish._run_simulate', return_value=0) as run_simulate:
            self.assertEqual(user.mqttpublish.main(['simulate', '--messages', 'packets.json', 'weewx.conf']), 0)

        self.assertEqual(run_simulate.call_count, 1)


if __name__ == '__main__':
    helpers.run_tests()
