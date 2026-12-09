from constants import NON_PAYG_TYPE
from payg_loan_system.devices.model.device import Device
from payg_loan_system.devices.model.product_sub_type import ProductSubType
from payg_loan_system.devices.non_payg_device_service import NonPAYGDeviceService
from shared.logger.loggers import Error
from shared.services.base_service import BaseService


class StockItemCreationService(BaseService):

    @classmethod
    def _add_from_data_and_user(cls, data, user, **kwargs):
        serial_number = ''.join(
            c for c in str(data.get('serial_number', '')).strip() if c.isprintable()
        )
        if not serial_number or len(serial_number) > 24:
            raise Error(
                'Serial number must be between 1 and 24 characters.',
                code='INVALID_SERIAL_NUMBER',
            )
        if Device.select(
            lambda d: d.SerialNumber.lower() == serial_number.lower() and d.type == NON_PAYG_TYPE
        ).first():
            raise Error('NPG_DEVICE_ALREADY_EXISTS')

        product_sub_type_name = None
        product_sub_type_id = data.get('product_sub_type_id')
        if product_sub_type_id not in (None, ''):
            product_sub_type = ProductSubType.get(id=int(product_sub_type_id))
            if not product_sub_type:
                raise Error(
                    'Product sub-type does not exist.',
                    code='PRODUCT_SUB_TYPE_NOT_FOUND',
                )
            if product_sub_type.device_type != NON_PAYG_TYPE:
                raise Error(
                    'Product sub-type is not set up for NPG device type.',
                    code='PRODUCT_SUB_TYPE_NOT_NPG',
                )
            if product_sub_type.is_serialized is False:
                raise Error(
                    'Product sub-type is not set up for serialized devices.',
                    code='PRODUCT_SUB_TYPE_NOT_SERIALIZED',
                )
            product_sub_type_name = product_sub_type.name

        device = NonPAYGDeviceService.create_non_payg_device(serial_number, product_sub_type_name)
        return device.stock_item
