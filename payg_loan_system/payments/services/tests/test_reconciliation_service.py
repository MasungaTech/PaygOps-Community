from datetime import datetime
from decimal import Decimal

from pony import orm

from core_system.users.services.user_getter_service import UserGetterService
from payg_loan_system.contracts.models.contract_status import ContractStatus
from payg_loan_system.contracts.models.reconciled_payment_type import ReconciledPaymentType
from payg_loan_system.contracts.services.reconciled_payment_service import ReconciledPaymentService
from payg_loan_system.payments.models.payment import Payment
from payg_loan_system.payments.models.wallet import PaymentWallet
from payg_loan_system.payments.services.payment_creation_service import PaymentCreationService
from payg_loan_system.payments.services.reconciliation_service import ReconciliationService
from sales_system.leads.models.lead_status import LeadStatus
from sales_system.leads.models.status_category import StatusCategory
from sales_system.leads.services.edit_lead_service import EditLeadService
from shared.helpers.client_creator import ClientCreator
from shared.services.settings_service import SettingsService


class TestReconciliationService:

    @orm.db_session
    def test_create_reconciliation_does_not_replace_explicit_zero_amount_with_payment_remaining(self):
        account = PaymentWallet(
            RegistrationDate=datetime.now(),
            FullName='PARTIAL_REC_ZERO_AMOUNT',
            operator=''
        )
        payment = Payment(
            Amount=200,
            Reference='PARTIAL_REC_ZERO_AMOUNT',
            PaymentTime=datetime.now(),
            PaymentReceptionTime=datetime.now(),
            PaymentWallet=account
        )
        orm.flush()

        assert ReconciledPaymentService.create_reconciliation(
            payment=payment,
            account=account,
            amount=0,
            type=ReconciledPaymentType.manual_adjustment,
            note='zero adjustment'
        ).amount == 0

    @orm.db_session
    def test_partial_lead_reconciliation_only_uses_requested_amount(self):
        user = UserGetterService.get_by_username("super_admin@test.com")
        lead = ClientCreator.create_lead(offer_data={
            'code': 'PARTIAL_LEAD_REC_OFFER',
            'name': 'Partial Lead Rec Offer',
            'type': 'Loan',
            'downpayment': 200,
            'registration_fee': 200,
            'time_to_ownership_in_days': 365,
            'time_given_at_start_in_days': 0,
            'base_price_amount': 1000,
            'raw_unit_cost': '',
            'family': 'Home',
            'base_price_time_in_days': 1,
            'automatic_unlock_code_sending': 'True',
            'in_use_for_new_leads': 'True',
            'can_be_approved_and_registered': 'True'
        })
        EditLeadService.edit_lead(lead, {
            'status': LeadStatus.get_first(StatusCategory.awaiting_payment).id,
            'offer_editing_locked': True,
        }, user)
        orm.flush()

        reference = f'test_partial_rec_lead{lead.id}'
        payment = PaymentCreationService.create_payment(
            reference,
            200,
            datetime.now(),
            f'UNROUTED_PARTIAL_REC_{lead.id}',
            phone_number=f'+23499{lead.id:07d}',
        )
        assert payment.remaining == 200

        ReconciliationService.get_answer_for_lead(lead, payment, amount=Decimal('100'), user=user)
        orm.flush()

        assert payment.total_reconciled == 100
        assert payment.remaining == 100
        assert lead.already_paid == 100

    # Contract on an offer that does not allow pro-rata payments (minimum payment 60) with 360 left
    # to pay and a pending repayment of 50 (below the minimum payment).
    def _create_contract_with_pending_payment(self, api_client, good_api_key, code, pending_reference):
        client = ClientCreator.create(api_client, good_api_key, offer_data={
            'code': code,
            'name': code,
            'allow_pro_rata': False,
            'time_to_ownership_in_days': 7,
            'time_given_at_start_in_days': 0,
            'base_price_amount': 60,
            'base_price_time_in_days': 1,
            'discount_price_1_amount': None,
            'discount_price_1_time_in_days': None,
            'discount_price_2_amount': None,
            'discount_price_2_time_in_days': None,
        }, extra_paid=60)
        contract = client.contracts.select().first()
        assert contract.get_outstanding_balance_discounted() == 360

        pending_payment = PaymentCreationService.create_payment(
            pending_reference, 50, datetime.now(), f'{code}_PENDING', phone_number=ClientCreator.phone
        )
        ReconciliationService.get_answer_for_contract(contract, pending_payment, Decimal('50'))
        orm.flush()
        assert contract.pending_amount == 50
        assert contract.status != ContractStatus.completed
        return contract

    def _reconcile_orphaned_payment_completing_contract(self, contract, code, reference):
        user = UserGetterService.get_by_username("super_admin@test.com")
        orphan = PaymentCreationService.create_payment(
            reference, 360, datetime.now(), f'{code}_ORPHAN', phone_number=f'+2348{contract.id:08d}'
        )
        orm.flush()
        assert orphan.remaining == 360

        # This used to fail with "You cannot create a reconciliation with 0 value"
        ReconciliationService.get_answer_for_contract(
            contract, orphan, Decimal('360'), orphan.PaymentWallet, user
        )
        orm.flush()
        return orphan

    @orm.db_session
    def test_reconciling_payment_completing_contract_with_pending_payment_leaves_remainder_as_client_pending(
        self, api_client, good_api_key
    ):
        code = 'REC_PENDING_COMPLETES_ALLOWED'
        previous = SettingsService.get_setting('AllowPendingPayments')
        SettingsService.set_setting('AllowPendingPayments', True)
        try:
            contract = self._create_contract_with_pending_payment(api_client, good_api_key, code, f'{code}_PEND')
            orphan = self._reconcile_orphaned_payment_completing_contract(contract, code, f'{code}_ORPH')

            assert contract.status == ContractStatus.completed
            assert contract.pending_amount == 0
            assert contract.get_outstanding_balance() == 0

            # 310 completes the contract together with the pending 50, the other 50 is kept for the client
            assert orphan.total_reconciled == 360
            assert orphan.remaining == 0
            used_by_repayment = sum(
                r.amount for r in orphan.not_reversed_reconciliations if r.type == ReconciledPaymentType.repayment
            )
            assert used_by_repayment == 310
            client_pending = [
                r for r in orphan.not_reversed_reconciliations
                if r.type == ReconciledPaymentType.payment_pending_reconciliation
            ]
            assert len(client_pending) == 1
            assert client_pending[0].amount == 50
            assert client_pending[0].person == contract.client.person
        finally:
            SettingsService.set_setting('AllowPendingPayments', previous)

    @orm.db_session
    def test_reconciling_payment_completing_contract_with_pending_payment_keeps_remainder_when_pending_not_allowed(
        self, api_client, good_api_key
    ):
        code = 'REC_PENDING_COMPLETES_NOT_ALLOWED'
        previous = SettingsService.get_setting('AllowPendingPayments')
        SettingsService.set_setting('AllowPendingPayments', False)
        try:
            contract = self._create_contract_with_pending_payment(api_client, good_api_key, code, f'{code}_PEND')
            orphan = self._reconcile_orphaned_payment_completing_contract(contract, code, f'{code}_ORPH')

            assert contract.status == ContractStatus.completed
            assert contract.pending_amount == 0

            # Only 310 is used, the remaining 50 stays available in the wallet
            assert orphan.total_reconciled == 310
            assert orphan.remaining == 50
            assert orphan.PaymentWallet.get_balance() == 50
        finally:
            SettingsService.set_setting('AllowPendingPayments', previous)
