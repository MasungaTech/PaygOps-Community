from uuid import uuid4

from pony.orm import db_session, flush

from config import API_PREFIX
from constants import NON_PAYG_TYPE
from payg_loan_system.devices.model.device import Device
from payg_loan_system.devices.model.product_sub_type import ProductSubType
from stock_management_system.stock_status import StockStatus


class TestStockItemCreationApi:

    @staticmethod
    def _post(api_client, api_key, payload):
        return api_client.post(
            API_PREFIX + '/stock_items',
            json=payload,
            headers={'Authorization': 'Bearer ' + api_key},
        )

    def test_create_stock_item(self, api_client, admin_api_key):
        with db_session:
            product_sub_type = ProductSubType(
                name='NPG create ' + uuid4().hex[:12],
                device_type=NON_PAYG_TYPE,
                is_serialized=True,
            )
            flush()
            product_sub_type_id = product_sub_type.id
        serial_number = uuid4().hex[:12]

        response = self._post(api_client, admin_api_key, {
            'serial_number': serial_number,
            'product_sub_type_id': product_sub_type_id,
        })

        assert response.status_code == 201, response.json
        body = response.json
        assert body['device'] == NON_PAYG_TYPE + '-' + serial_number
        assert body['status'] == StockStatus.orphaned
        assert body['movements'] == []
        assert body['user'] is None
        assert body['client'] is None
        assert body['entity'] is None
        assert 'serial_number' not in body
        assert 'product_sub_type_id' not in body

        with db_session:
            device = Device.get(SerialNumber=serial_number, type=NON_PAYG_TYPE)
            assert device.product_sub_type.id == product_sub_type_id
            assert device.stock_item.id == body['id']
            assert device.stock_item.status == StockStatus.orphaned

    def test_create_stock_item_rejects_duplicate_serial_ignoring_case(self, api_client, admin_api_key):
        serial_number = 'AbC' + uuid4().hex[:8]

        first = self._post(api_client, admin_api_key, {'serial_number': serial_number})
        assert first.status_code == 201, first.json

        duplicate = self._post(api_client, admin_api_key, {'serial_number': serial_number.lower()})

        assert duplicate.status_code == 400, duplicate.json
        assert duplicate.json['error'] == 'NPG_DEVICE_ALREADY_EXISTS'

    def test_create_stock_item_requires_add_devices(self, api_client, api_key_bad_permissions):
        response = self._post(api_client, api_key_bad_permissions, {
            'serial_number': uuid4().hex[:12],
        })

        assert response.status_code == 403, response.json
