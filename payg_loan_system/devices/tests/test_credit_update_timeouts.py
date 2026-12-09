"""
Device cloud credit_updates call made while PaygOps is answering an HTTP request
(e.g. POST /payments from the Gateway).

Incident 2026-10-29: the call used timeout=90 with up to 5 attempts while the
Gateway gives up after 30s and gunicorn kills the worker at 90s. These tests pin
the request-path budget below the Gateway timeout and make the credit update
uuid stable so a retry of the same payment cannot credit the device twice.
"""
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import mock
import pytest
import requests
from flask import Flask
from pony.orm import db_session, flush, rollback, select

from payg_loan_system.devices.device_api.device_api_errors import DeviceAPIError
from payg_loan_system.devices.device_api.device_api_request_service import DeviceAPIHelperV2
from payg_loan_system.devices.model.offline_token_model import OfflineTokenConfig, TokenType
from payg_loan_system.devices.services.create_device_service import DeviceCreateService
from payg_loan_system.devices.services.offline_token_service import OfflineTokenService
from shared.api_helpers.client_helpers.api_helper_object import APIHelper, TestAPIHelper

GATEWAY_TIMEOUT_SECONDS = 30
MODULE = 'payg_loan_system.devices.device_api.device_api_request_service'


def _device(serial='OVES0001', device_type='OVS'):
    return SimpleNamespace(SerialNumber=serial, type=device_type)


def _repayment(*payment_ids):
    return SimpleNamespace(reconciled_payments=[
        SimpleNamespace(linked_payment=SimpleNamespace(id=pid) if pid is not None else None)
        for pid in payment_ids
    ])


def _credit_data(value='2026-11-10T12:00:00'):
    return {'credit_update_type': 'ADD_CREDIT', 'credit_value': value}


def _helper_with_mock_api():
    api = mock.Mock()
    api.post.return_value = {'token': '123 456 789', 'credit_value': '2026-11-10T12:00:00'}
    return DeviceAPIHelperV2(api, {}), api


class TestOfflineDisablePaygToken:

    def test_disable_payg_pending_token_drops_missing_credit_value(self):
        helper, api = _helper_with_mock_api()
        api.post.return_value = {
            'uuid': 'disable-1',
            'token': '111 222 333',
            'credit_value': 'None',
            'credit_update_type': 'DISABLE_PAYG',
        }
        result = helper.generate_offline_token(_device(), SimpleNamespace(
            credit_value=0, unit='DAYS', type='DISABLE_PAYG'
        ))
        assert result['credit_value'] is None
        assert result['token'] == '111 222 333'

    def test_disable_payg_pending_token_drops_null_credit_value(self):
        helper, api = _helper_with_mock_api()
        api.post.return_value = {
            'uuid': 'disable-2',
            'token': '444 555 666',
            'credit_value': None,
        }
        result = helper.generate_offline_token(_device(), SimpleNamespace(
            credit_value=None, unit='DAYS', type='DISABLE_PAYG'
        ))
        assert result['credit_value'] is None

    def test_add_credit_pending_token_keeps_credit_value(self):
        helper, api = _helper_with_mock_api()
        api.post.return_value = {
            'uuid': 'add-1',
            'token': '777 888 999',
            'credit_value': 7,
        }
        result = helper.generate_offline_token(_device(), SimpleNamespace(
            credit_value=7, unit='DAYS', type='ADD_CREDIT'
        ))
        assert result['credit_value'] == 7


class TestCreditUpdateTimeoutBudget:

    def test_request_path_uses_short_timeout_and_single_attempt(self):
        helper, api = _helper_with_mock_api()
        with Flask(__name__).test_request_context('/api/v1/payments', method='POST'), \
                mock.patch.object(DeviceAPIHelperV2, '_create_token_from_result'):
            helper.post_credit_update(_device(), _credit_data())
        kwargs = api.post.call_args.kwargs
        assert kwargs['max_attempts'] == DeviceAPIHelperV2.REQUEST_CREDIT_UPDATE_ATTEMPTS
        connect, read = kwargs['timeout']
        assert (connect, read) == DeviceAPIHelperV2.REQUEST_CREDIT_UPDATE_TIMEOUT
        assert connect == 3
        assert read == 22
        assert read < GATEWAY_TIMEOUT_SECONDS

    def test_background_path_keeps_long_timeout(self):
        # Celery tasks (fix_payment_processing, force_sync_devices) are not
        # raced by the Gateway, they keep the long timeout and default retries.
        helper, api = _helper_with_mock_api()
        with mock.patch.object(DeviceAPIHelperV2, '_create_token_from_result'):
            helper.post_credit_update(_device(), _credit_data())
        kwargs = api.post.call_args.kwargs
        assert kwargs['timeout'] == 90
        assert kwargs.get('max_attempts') is None

    def test_request_path_timeout_fails_fast_without_retry(self):
        api = APIHelper('https://device-cloud.invalid/api/v2/', 'jwt')
        helper = DeviceAPIHelperV2(api, {})
        with Flask(__name__).test_request_context('/api/v1/payments', method='POST'), \
                mock.patch.object(api.session, 'post', side_effect=requests.exceptions.ReadTimeout('slow')) as post, \
                mock.patch('shared.api_helpers.client_helpers.api_helper_object.time.sleep') as sleep:
            with pytest.raises(DeviceAPIError) as error:
                helper.post_credit_update(_device(), _credit_data())
        assert error.value.type == 'API_NETWORKING_ERROR'
        assert post.call_count == 1
        sleep.assert_not_called()
        connect, read = post.call_args.kwargs['timeout']
        assert (connect, read) == DeviceAPIHelperV2.REQUEST_CREDIT_UPDATE_TIMEOUT
        assert connect == 3
        assert read == 22
        assert read < GATEWAY_TIMEOUT_SECONDS


class TestAPIHelperMaxAttempts:

    def test_max_attempts_limits_retries_on_timeout(self):
        api = APIHelper('https://device-cloud.invalid/', 'jwt')
        with mock.patch.object(api.session, 'post', side_effect=requests.exceptions.ConnectTimeout('down')) as post, \
                mock.patch('shared.api_helpers.client_helpers.api_helper_object.time.sleep'):
            with pytest.raises(Exception):
                api.post('credit_updates/x', data={}, timeout=(5, 15), max_attempts=1)
        assert post.call_count == 1

    def test_default_attempts_unchanged(self):
        api = APIHelper('https://device-cloud.invalid/', 'jwt')
        with mock.patch.object(api.session, 'post', side_effect=requests.exceptions.ConnectTimeout('down')) as post, \
                mock.patch('shared.api_helpers.client_helpers.api_helper_object.time.sleep'):
            with pytest.raises(Exception):
                api.post('credit_updates/x', data={})
        assert post.call_count == APIHelper.MAX_RETRIES


class TestCreditUpdateUuid:

    @staticmethod
    def _posted_uuid(helper, api, device, data, repayments):
        with mock.patch.object(DeviceAPIHelperV2, '_create_token_from_result'):
            helper.post_credit_update(device, dict(data), repayments=repayments)
        url = api.post.call_args.args[0]
        assert url.startswith(DeviceAPIHelperV2.CREDIT_UPDATES)
        return url[len(DeviceAPIHelperV2.CREDIT_UPDATES):]

    def test_same_payment_retried_reuses_uuid(self):
        # Retrying the same payment (Gateway re-send, hourly fix_payment_processing)
        # after a timeout must hit the same device cloud credit update, which the
        # device cloud returns as-is instead of crediting the device again.
        helper, api = _helper_with_mock_api()
        first = self._posted_uuid(helper, api, _device(), _credit_data(), [_repayment(101)])
        # repayments are rebuilt after a rollback: new objects, same payment
        second = self._posted_uuid(helper, api, _device(), _credit_data(), [_repayment(101)])
        assert first == second

    def test_uuid_keeps_device_cloud_format(self):
        helper, api = _helper_with_mock_api()
        uuid = self._posted_uuid(helper, api, _device(), _credit_data(), [_repayment(101)])
        parts = uuid.split('-')
        assert [len(p) for p in parts] == [8, 8, 8]
        assert all(c in '0123456789abcdef' for c in ''.join(parts))

    @pytest.mark.parametrize('other_device, other_data, other_repayments', [
        (_device(serial='OVES0002'), _credit_data(), [_repayment(101)]),
        (_device(), _credit_data(value='2026-11-17T12:00:00'), [_repayment(101)]),
        (_device(), {'credit_update_type': 'DISABLE_PAYG', 'credit_value': '2026-11-10T12:00:00'}, [_repayment(101)]),
        (_device(), _credit_data(), [_repayment(102)]),
        (_device(), _credit_data(), [_repayment(101), _repayment(102)]),
    ])
    def test_different_credit_update_gets_different_uuid(self, other_device, other_data, other_repayments):
        helper, api = _helper_with_mock_api()
        base = self._posted_uuid(helper, api, _device(), _credit_data(), [_repayment(101)])
        other = self._posted_uuid(helper, api, other_device, other_data, other_repayments)
        assert base != other

    def test_without_payments_uuid_is_random(self):
        # Manual syncs and offline token generation are not tied to a payment:
        # keep a fresh uuid per call as before.
        helper, api = _helper_with_mock_api()
        first = self._posted_uuid(helper, api, _device(), _credit_data(), None)
        second = self._posted_uuid(helper, api, _device(), _credit_data(), None)
        third = self._posted_uuid(helper, api, _device(), _credit_data(), [_repayment(None)])
        assert len({first, second, third}) == 3


class TestGenerateOfflineTokenBatch:

    @db_session
    def test_generation_clears_pending_then_stores_one_token_per_config(self):
        try:
            device_type = '1WY'
            existing_orders = list(select(c.order for c in OfflineTokenConfig if c.device_type == device_type))
            next_order = max(existing_orders) + 1 if existing_orders else 0
            OfflineTokenConfig(
                device_type=device_type,
                order=next_order,
                type=TokenType.add_credit,
                credit_value=Decimal('7'),
                unit='DAYS'
            )
            OfflineTokenConfig(
                device_type=device_type,
                order=next_order + 1,
                type=TokenType.disable_payg,
                credit_value=Decimal('0'),
                unit='DAYS'
            )
            device = DeviceCreateService.create(str(uuid4()), device_type, 1)
            flush()

            calls = []
            original_post = TestAPIHelper.post

            def recording_post(helper, partial_url, params=None, data=None, expected_schema=None, timeout=30, max_attempts=None):
                calls.append((partial_url, data))
                return original_post(helper, partial_url, params, data, expected_schema, timeout, max_attempts)

            with mock.patch.object(TestAPIHelper, 'post', recording_post):
                OfflineTokenService.generate_tokens_for_device(device)
            flush()

            assert len(calls) == 2
            assert calls[0][0] == DeviceAPIHelperV2.CLEAR_PENDING_CREDIT_UPDATES.format(device.SerialNumber)
            assert calls[0][1] is None
            assert calls[1][0] == DeviceAPIHelperV2.BATCH_CREDIT_UPDATES
            sent = calls[1][1]['credit_updates']
            sent_types = [item['credit_update_type'] for item in sent]
            assert TokenType.add_credit in sent_types
            disable_items = [item for item in sent if item['credit_update_type'] == TokenType.disable_payg]
            assert disable_items
            assert all(set(item) == {'credit_update_type', 'status'} for item in disable_items)

            live = list(device.offline_tokens.filter(lambda token: not token.deleted and not token.used))
            assert len(live) == OfflineTokenService.expected_offline_token_count(device)
            assert len(live) == len(sent_types)
            assert any(
                token.type == TokenType.add_credit and token.credit_value == Decimal('7')
                for token in live
            )
            assert any(
                token.type == TokenType.disable_payg and token.credit_value is None
                for token in live
            )
        finally:
            rollback()
