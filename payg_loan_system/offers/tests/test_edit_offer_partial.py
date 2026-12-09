from pony.orm import db_session, flush

from core_system.operational_entities.services.operational_entities_getter import (
    OperationalEntitiesGetterService,
)
from payg_loan_system.offers.services.create_offer_service import CreateOfferService
from payg_loan_system.offers.services.edit_offer_service import EditOfferService


class TestEditOfferPartialUpdate:

    @staticmethod
    def _entity_ids_for_user(user, count=2):
        entities = OperationalEntitiesGetterService.get_list(user, only_hierarchical=True)
        return [e.id for e in entities[:count]]

    @db_session
    def test_notes_only_edit_keeps_entity_restrictions(self, super_admin_user):
        user = super_admin_user()
        lead_id, contract_id = self._entity_ids_for_user(user)
        offer = CreateOfferService.add_from_data_and_user({
            'name': 'TEST_EDIT_NOTES_ONLY',
            'code': 'TEST_EDIT_NOTES_ONLY',
            'type': 'Loan',
            'time_to_ownership_in_days': 365,
            'downpayment': 30,
            'time_given_at_start_in_days': 5,
            'base_price_amount': 5,
            'base_price_time_in_days': 1,
            'discount_price_1_amount': 6,
            'discount_price_1_time_in_days': 2,
            'family': 'Home',
            'can_be_approved_and_registered': True,
            'in_use_for_new_leads': True,
            'approval_required': False,
            'device_type': 'NPG',
            'raw_unit_cost': 2000,
            'lighting_global_compliant': True,
            'add_entities_allowed_for_leads_ids': [lead_id],
            'add_entities_allowed_for_contracts_ids': [contract_id],
            'notes': 'before',
        }, user)
        flush()

        EditOfferService.edit_from_data_and_user(offer, {'notes': 'after'}, user)
        flush()

        assert offer.notes == 'after'
        assert [e.id for e in offer.entities_allowed_for_leads] == [lead_id]
        assert [e.id for e in offer.entities_allowed_for_contracts] == [contract_id]

    @db_session
    def test_notes_only_edit_keeps_payment_day_of_month(self, super_admin_user):
        user = super_admin_user()
        offer = CreateOfferService.add_from_data_and_user({
            'name': 'TEST_EDIT_NOTES_PAYMENT_DAY',
            'code': 'TEST_EDIT_NOTES_PAYMENT_DAY',
            'type': 'Time Based',
            'downpayment': 30,
            'time_given_at_start_in_days': 5,
            'base_price_amount': 5,
            'base_price_time_in_days': 1,
            'discount_price_1_amount': 6,
            'discount_price_1_time_in_days': 2,
            'family': 'Home',
            'can_be_approved_and_registered': True,
            'in_use_for_new_leads': True,
            'approval_required': False,
            'device_type': 'NPG',
            'raw_unit_cost': 2000,
            'lighting_global_compliant': True,
            'payment_frequency': 'MONTHLY',
            'payment_day_of_month': 15,
            'notes': 'before',
        }, user)
        flush()

        EditOfferService.edit_from_data_and_user(offer, {'notes': 'after'}, user)
        flush()

        assert offer.notes == 'after'
        assert offer.payment_day_of_month == 15
