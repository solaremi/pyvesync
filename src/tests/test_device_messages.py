"""get_device_messages() and the opt-in fetch in update().

The responses are based on getUnReadMessagesByUserV2 responses for a
LUH-O451S-WUS, with the identifiers replaced.
"""

import logging
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from base_test_cases import TestBase
from defaults import TestDefaults
from utils import parse_args

from pyvesync import VeSync
from pyvesync.const import DeviceMessageTypes
from pyvesync.utils.errors import (
    VeSyncAPIResponseError,
    VeSyncInvalidCredentialsError,
    VeSyncServerError,
)
from pyvesync.utils.logs import LibraryLogger

CID = 'device-cid'
ENDPOINT = '/cloud/v2/push/getUnReadMessagesByUserV2'


def _message(message_id: str, msg_type: str, timestamp: str) -> dict:
    return {
        'msgType': msg_type,
        'messageId': message_id,
        'title': 'Humidifier',
        'body': 'Text in the account language',
        'messageIconUrl': 'https://image.vesync.com/icon.png',
        'messageTimestamp': timestamp,  # The API sends a string.
        'extend': {},
        'webUrl': None,
        'deviceId': CID,
    }


LIFTED = _message('msg-1', 'humidifier:device:tankHasBeenLifted', '1798030359000')
EMPTY = _message('msg-2', 'humidifier:device:stopWorkingCauseLackWater', '1798033647000')


def _response(*messages: dict) -> tuple[dict, int]:
    devices = [
        {
            'sessionName': 'Humidifier',
            'sessionId': f'{TestDefaults.account_id}:{CID}',
            'iconUrl': 'https://image.vesync.com/device.png',
            'type': 'wifi',
            'deviceId': CID,
            'deviceName': 'Humidifier',
            'roomName': None,
            'homeName': "someone's Home",
            'messageArr': list(messages),
        }
    ]
    return (
        {
            'traceId': TestDefaults.trace_id,
            'code': 0,
            'msg': 'request success',
            'result': {
                'timestamp': 1798033700000,
                'shareNotificationArr': [],
                'deviceNotificationArr': devices if messages else [],
                'userNotificationArr': {},
                'mallNotificationArr': {},
                'communityNotificationArr': {},
            },
        },
        200,
    )


class TestGetDeviceMessages(TestBase):
    """get_device_messages() request and response parsing."""

    def test_messages_parsed_and_sorted(self):
        self.mock_api.return_value = _response(EMPTY, LIFTED)
        messages = self.run_in_loop(self.manager.get_device_messages)
        assert [message.message_id for message in messages] == ['msg-1', 'msg-2']
        assert messages[0].message_type == DeviceMessageTypes.HUMIDIFIER_TANK_LIFTED
        assert messages[1].message_type == DeviceMessageTypes.HUMIDIFIER_WATER_LACKS
        assert messages[1].cid == CID
        assert messages[1].timestamp == datetime.fromtimestamp(1798033647, UTC)

    def test_request(self):
        self.mock_api.return_value = _response()
        since = datetime(2026, 12, 23, 12, tzinfo=UTC)
        assert self.run_in_loop(self.manager.get_device_messages, since) == []
        assert self.mock_api.call_args.args[:2] == (ENDPOINT, 'post')
        sent = parse_args(self.mock_api)['json_object']
        sent = sent if isinstance(sent, dict) else sent.to_dict()
        assert sent['method'] == 'getUnReadMessagesByUserV2'
        assert sent['startTimestamp'] == int(since.timestamp() * 1000)
        assert sent['token'] == TestDefaults.token
        assert sent['accountID'] == TestDefaults.account_id

    def test_default_window_is_one_day(self):
        self.mock_api.return_value = _response()
        self.run_in_loop(self.manager.get_device_messages)
        sent = parse_args(self.mock_api)['json_object']
        sent = sent if isinstance(sent, dict) else sent.to_dict()
        expected = (datetime.now(UTC) - timedelta(hours=24)).timestamp() * 1000
        assert abs(sent['startTimestamp'] - expected) < 60_000

    def test_unknown_type_is_passed_through(self):
        self.mock_api.return_value = _response(_message('x', 'new:device:code', '1'))
        messages = self.run_in_loop(self.manager.get_device_messages)
        assert messages[0].message_type == 'new:device:code'

    @pytest.mark.parametrize(
        'response',
        [
            None,
            {'traceId': '1', 'code': -11000061, 'msg': 'illegal argument'},
            {'traceId': '1', 'code': 0, 'msg': '', 'result': None},
            {'traceId': '1', 'code': 0, 'msg': '', 'result': {}},
        ],
    )
    def test_invalid_response_raises(self, response):
        self.mock_api.return_value = (response, 200)
        with pytest.raises(VeSyncAPIResponseError):
            self.run_in_loop(self.manager.get_device_messages)

    def test_account_and_home_are_redacted(self):
        text = '"sessionId": "12345:abc", "homeName": "someone\'s Home"'
        with patch.object(LibraryLogger, 'shouldredact', True):
            redacted = LibraryLogger.redactor(text)
        assert '12345' not in redacted
        assert 'someone' not in redacted


class TestUpdateDeviceMessages(TestBase):
    """update() fetches messages only when enabled."""

    @pytest.fixture(autouse=True)
    def no_device_calls(self, setup):
        with (
            patch.object(VeSync, 'get_devices', new=AsyncMock(return_value=True)),
            patch.object(VeSync, 'update_all_devices', new=AsyncMock()),
        ):
            yield

    def test_disabled_by_default(self):
        assert self.manager.device_messages_enabled is False
        self.run_in_loop(self.manager.update)
        self.mock_api.assert_not_called()
        assert self.manager.device_messages == []

    def test_each_message_returned_once(self):
        self.manager.device_messages_enabled = True
        self.mock_api.return_value = _response(LIFTED)
        self.run_in_loop(self.manager.update)
        assert [m.message_id for m in self.manager.device_messages] == ['msg-1']
        # The API returns the first message again with a new one.
        self.mock_api.return_value = _response(LIFTED, EMPTY)
        self.run_in_loop(self.manager.update)
        assert [m.message_id for m in self.manager.device_messages] == ['msg-2']
        self.run_in_loop(self.manager.update)
        assert self.manager.device_messages == []

    def test_disabling_stops_requests_and_clears_messages(self):
        self.manager.device_messages_enabled = True
        self.mock_api.return_value = _response(LIFTED)
        self.run_in_loop(self.manager.update)
        self.manager.device_messages_enabled = False
        self.mock_api.reset_mock()
        self.run_in_loop(self.manager.update)
        self.mock_api.assert_not_called()
        assert self.manager.device_messages == []

    def test_error_does_not_fail_update(self):
        self.manager.device_messages_enabled = True
        self.mock_api.return_value = _response(LIFTED)
        self.run_in_loop(self.manager.update)
        self.mock_api.side_effect = VeSyncServerError('server down')
        with self.caplog.at_level(logging.WARNING, logger='pyvesync.vesync'):
            self.run_in_loop(self.manager.update)
        assert 'Error getting device messages: server down' in self.caplog.text
        assert self.manager.device_messages == []

    def test_rejected_credentials_are_raised(self):
        self.manager.device_messages_enabled = True

        def reject(*_args, **_kwargs):
            self.manager._reauth_stopped = True
            raise VeSyncInvalidCredentialsError('rejected')

        self.mock_api.side_effect = reject
        with pytest.raises(VeSyncInvalidCredentialsError):
            self.run_in_loop(self.manager.update)
