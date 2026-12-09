from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from pony.orm import db_session, flush, rollback, select

from core_system.users.models.user_model import User
from payg_loan_system.devices.model.offline_token_model import OfflineToken, OfflineTokenConfig, TokenType
from payg_loan_system.devices.services.create_device_service import DeviceCreateService
from payg_loan_system.devices.services.offline_token_service import OfflineTokenService
from stock_management_system.models import StockMovement
from stock_management_system.stock_status import StockStatus


class TestOfflineTokenBackfill:

    @db_session
    def test_selects_devices_with_fewer_live_tokens_than_configs(self):
        try:
            user = User.select().first()
            device_type = '1WY'
            existing_orders = list(select(c.order for c in OfflineTokenConfig if c.device_type == device_type))
            next_order = max(existing_orders) + 1 if existing_orders else 0
            for offset in (0, 1):
                OfflineTokenConfig(
                    device_type=device_type,
                    order=next_order + offset,
                    type=TokenType.add_credit,
                    credit_value=Decimal('1'),
                    unit='DAYS'
                )

            missing_device = self._device_with_user(device_type, user)
            complete_device = self._device_with_user(device_type, user)
            flush()
            expected = OfflineTokenService.expected_offline_token_count(missing_device)
            assert expected >= 2
            for index in range(expected):
                OfflineToken(
                    device=complete_device,
                    uuid=str(uuid4()),
                    token=str(index),
                    type=TokenType.add_credit,
                    unit='DAYS'
                )
            flush()

            missing = OfflineTokenService.devices_missing_offline_tokens()
            assert missing_device.id in missing
            assert complete_device.id not in missing
        finally:
            rollback()

    @staticmethod
    def _device_with_user(device_type, user):
        device = DeviceCreateService.create(str(uuid4()), device_type, 1)
        StockMovement(
            stock_item=device.stock_item,
            date=datetime.now() + timedelta(seconds=1),
            destination_status=StockStatus.with_user,
            destination_user=user,
            note=''
        )
        return device
