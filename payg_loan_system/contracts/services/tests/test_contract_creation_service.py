from decimal import Decimal

import pytest
from payg_loan_system.contracts.models.repayment_discount_types import ContractRepaymentDiscountTypes
from mock import patch
from flask_login import current_user
from pony.orm import db_session, flush
from core_system.users.services.user_getter_service import UserGetterService
from payg_loan_system.actions.registration import register_lead
from payg_loan_system.contracts.models.addon_category import AddOnCategory
from payg_loan_system.contracts.models.addons_model import AddOnLoanExtensionMode, AddOnType
from payg_loan_system.contracts.models.contract_status import ContractStatus
from payg_loan_system.contracts.services.addon_service import AddonService
from payg_loan_system.contracts.services.addons.addon_offer_service import AddonOfferService
from payg_loan_system.contracts.services.contract_creation_service import ContractCreationService
from payg_loan_system.contracts.services.tests.factories import ContractFactory, DeviceFactory
from payg_loan_system.offers.tests.factories import TimeOfferFactory
from sales_system.leads.tests.factories import LeadFactory
from shared.helpers.client_creator import ClientCreator
from shared.logger.loggers import Error


class TestContractCreationService:

    @staticmethod
    def _check_error(lead, device, user, error_name, data=None):
        try:
            ContractCreationService.create_from_lead_and_device(lead=lead, device=device, acting_user=user)
        except Error as error:
            assert error.args[0] == error_name
            if data:
                assert error.data == data
        else:
            raise Exception(f'Error {error} not raised')

    def test_lead_not_approved(self):
        lead = LeadFactory.stub()
        lead.decision = False
        device = DeviceFactory.stub(contracts=None)

        self._check_error(lead, device, current_user, 'LEAD_NOT_APPROVED')

    # We currently prevent the creation of multiple contracts on one client
    @db_session
    def test_lead_already_has_client(self, api_client, good_api_key):
        lead = LeadFactory.stub()
        lead.installed = True
        lead.person.client = ClientCreator.create(api_client, good_api_key)
        device = DeviceFactory.stub(contract=None)

        self._check_error(lead, device, current_user, 'LEAD_ALREADY_REGISTERED', {'client_id': lead.person.client.id})

    def test_lead_offer_not_exists(self):
        lead = LeadFactory.stub()
        lead.offer = None
        device = DeviceFactory.stub(contract=None)
        lead.deposit_paid = True
        
        self._check_error(lead, device, current_user, 'OFFER_DOES_NOT_EXIST')

    def test_lead_offer_disabled(self):
        lead = LeadFactory.stub()
        lead.offer = TimeOfferFactory.stub(in_use=False)
        device = DeviceFactory.stub(contract=None)
        lead.deposit_paid = True

        self._check_error(lead, device, current_user, 'OFFER_DISABLED')

    @patch('payg_loan_system.contracts.services.contract_creation_service.SettingsService.get_setting')
    def test_lead_device_incompatible_with_offer(self, mock_get_setting):
        mock_get_setting.return_value = 'require_device'
        lead = LeadFactory.stub()
        lead.offer = TimeOfferFactory.stub(device_type='XXX')
        lead.deposit_paid = True
        device = DeviceFactory.stub(contract=None)

        self._check_error(lead, device, current_user, 'DEVICE_NOT_ALLOWED_ON_OFFER')

    @patch('payg_loan_system.contracts.services.contract_creation_service.SettingsService.get_setting')
    def test_lead_device_already_used(self, mock_get_setting):
        mock_get_setting.return_value = 'require_device'
        lead = LeadFactory.stub()
        lead.offer = TimeOfferFactory.stub()
        lead.deposit_paid = True
        device = DeviceFactory.stub(contract=None)
        device.contract = ContractFactory.stub()

        self._check_error(lead, device, current_user, 'DEVICE_ALREADY_REGISTERED', {'device_owner_id': device.contract.client.id})

    def test_lead_no_deposit_payment(self):
        lead = LeadFactory.stub()
        lead.offer = TimeOfferFactory.stub()
        device = DeviceFactory.stub(contract=None)

        with patch.object(lead, 'deposit_paid', False, create=True):
            self._check_error(lead, device, current_user, 'LEAD_INITIAL_PAYMENT_NOT_PAID')

    @db_session
    def test_initial_repayment_creation_for_lead_with_pending_reconciled_payments(self, api_client, good_api_key):

        lead = ClientCreator.create_lead()
        ClientCreator.register_lead(api_client, good_api_key, lead, extra_paid=Decimal('50'))
        flush()
        assert lead.contract.repayments.select()[:][-1].discount_type != ContractRepaymentDiscountTypes.downpayment
        assert lead.contract.repayments.select()[:][-1].amount == 50

    @db_session
    def test_initial_repayment_creation_for_lead_with_pending_reconciled_payments_below_minimum(self, api_client, good_api_key):
        lead = ClientCreator.create_lead()
        ClientCreator.register_lead(api_client, good_api_key, lead, extra_paid=Decimal('0.5'))
        assert lead.contract.repayments.select()[:][-1].discount_type == ContractRepaymentDiscountTypes.downpayment

    @db_session
    def test_full_prepay_on_zero_value_offer_with_loan_addons_completes_without_device(
        self, api_client, good_api_key
    ):
        """
        Offer with 0 downpayment / 0 value, loan value from amount-mode add-ons.
        Collecting the full contract value at downpayment must reconcile onto the
        new contract even when registration has no device (cannot auto-activate).
        """
        user = UserGetterService.get_by_username('super_admin@test.com')
        lead = ClientCreator.create_lead(offer_data={
            'code': 'ZERO_VALUE_ADDON_PREPAY',
            'name': 'Zero value addon prepay',
            'type': 'Loan',
            'downpayment': 0,
            'time_to_ownership_in_days': 100,
            'time_given_at_start_in_days': 0,
            'base_price_amount': 0,
            'base_price_time_in_days': 1,
            'family': 'Home',
            'automatic_unlock_code_sending': 'True',
            'in_use_for_new_leads': 'True',
            'can_be_approved_and_registered': 'True',
            'linked_to_product': False,
        })
        addon_offer = AddonOfferService.create(
            user,
            'Agricultural lime test',
            'AGRI_LIME_PREPAY_TEST',
            '100',
            AddOnCategory.get(name='Product'),
            AddOnType.loan,
            need_approval=False,
            available=True,
            loan_mode=AddOnLoanExtensionMode.amount,
            pre_sales=True,
            downpayment='20',
        )
        AddonService.create(None, addon_offer.last_version, 5, user, lead=lead)
        flush()

        # Addon DP 100 + loan portion 400 = 500 total; pay the full amount at deposit.
        assert lead.downpayment == Decimal('100')
        assert lead.future_contract_value == Decimal('500')
        ClientCreator.pay_deposit_for_lead(api_client, good_api_key, lead, extra_paid=Decimal('500'))
        lead = type(lead).get(id=lead.id)
        assert lead.deposit_paid
        assert lead.already_paid == Decimal('500')

        answer = register_lead(user, lead, this_device=None)
        assert answer[0]['success'], answer
        contract = lead.contract
        assert contract is not None
        assert contract.linked_device is None
        assert contract.pending_amount == 0
        assert contract.get_outstanding_balance_discounted() == 0
        assert contract.status == ContractStatus.completed
