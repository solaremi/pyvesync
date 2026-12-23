"""Models for the messages VeSync sends about devices.

These are the messages the VeSync app shows as push notifications, for example
when a humidifier stops because its tank is empty.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from pyvesync.models.base_models import (
    DefaultValues,
    RequestBaseModel,
    ResponseBaseModel,
    ResponseCodeModel,
)


@dataclass(frozen=True)
class DeviceMessage:
    """A message about a device.

    Attributes:
        message_id (str): Unique ID of the message.
        message_type (str): Language-independent message code. Known codes are in
            [`DeviceMessageTypes`][pyvesync.const.DeviceMessageTypes]; other codes
            are passed through unchanged.
        cid (str): CID of the device the message is about.
        title (str | None): Title, usually the device name.
        body (str | None): Text in the language of the account.
        timestamp (datetime): Time of the message, in UTC.
    """

    message_id: str
    message_type: str
    cid: str
    title: str | None
    body: str | None
    timestamp: datetime


@dataclass
class RequestUnreadMessagesModel(RequestBaseModel):
    """Request model for the unread messages of the account."""

    accountID: str
    timeZone: str
    token: str
    userCountryCode: str
    startTimestamp: int
    acceptLanguage: str = DefaultValues.acceptLanguage
    traceId: str = field(default_factory=DefaultValues.traceId)
    appVersion: str = DefaultValues.appVersion
    phoneBrand: str = DefaultValues.phoneBrand
    phoneOS: str = DefaultValues.phoneOS
    method: str = 'getUnReadMessagesByUserV2'
    debugMode: bool = False


@dataclass
class UnreadMessageModel(ResponseBaseModel):
    """A message in the unread messages response."""

    msgType: str
    messageId: str
    messageTimestamp: int
    deviceId: str
    title: str | None = None
    body: str | None = None


@dataclass
class DeviceNotificationModel(ResponseBaseModel):
    """The messages of one device in the unread messages response."""

    messageArr: list[UnreadMessageModel]


@dataclass
class UnreadMessagesResultModel(ResponseBaseModel):
    """Result of the unread messages response."""

    deviceNotificationArr: list[DeviceNotificationModel]


@dataclass
class ResponseUnreadMessagesModel(ResponseCodeModel):
    """Response model for the unread messages of the account."""

    result: UnreadMessagesResultModel
