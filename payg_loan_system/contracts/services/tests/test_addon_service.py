from datetime import datetime, time
from decimal import Decimal

from pony.orm.core import flush
from core_system.operational_entities.services.edit_operational_entity_service import EditOperationalEntityService
from core_system.operational_entities.services.operational_entities_getter import OperationalEntitiesGetterService
from payg_loan_system.contracts.models.addon_category import AddOnCategory
from payg_loan_system.contracts.services.addons.addon_offer_version_service import AddonOfferVersionService
from payg_loan_system.contracts.services.addons.addon_offer_getter_service import AddonOfferGetterService
from payg_loan_system.contracts.services.addons.addon_offer_version_getter_service import AddonOfferVersionGetterService
from payg_loan_system.contracts.models.contract_status import ContractStatus
from payg_loan_system.offers.models import Offer, OfferType
from payg_loan_system.offers.services.create_offer_service import CreateOfferService
import pytest
from payg_loan_system.contracts.models.addons_model import AddOnLoanExtensionMode
from pony.orm import db_session
from payg_loan_system.contracts.services.addon_service import AddonService
from payg_loan_system.contracts.services.addons.addon_offer_service import AddonOfferService, AddOnType
from payg_loan_system.offers.services.edit_offer_service import EditOfferService
from shared.helpers.client_creator import ClientCreator
from core_system.users.services.user_getter_service import UserGetterService
from payg_loan_system.payments.services.reconciliation_service import ReconciliationService
from messages_system.services.message_service import MessageService


class TestAddonService:

    @db_session
    def test_create_addon(self, api_client, good_api_key):

        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()

        offer = AddonOfferService.create(
            user,
            "OFFER 1",
            "OFFERTOTESTADDONS",
            "15.56",
            AddOnCategory.get(name="Product"),
            AddOnType.lump_sum,
            available=True
        )

        AddonService.create(contract, offer.last_version, 1, user)
        AddonService.create(contract, offer.last_version, 1., user)
        AddonService.create(contract, offer.last_version, 1.00, user)
        AddonService.create(contract, offer.last_version, 1.000, user)

    @db_session
    def test_create_addon_offer_not_available(self, api_client, good_api_key):

        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()

        offer = AddonOfferService.create(
            user,
            "OFFER 2",
            "OFFERTOTESTADDONS2",
            "15.56",
            AddOnCategory.get(name="Product"),
            AddOnType.lump_sum,
            available=False
        )
        with pytest.raises(Exception) as error:
            AddonService.create(contract, offer.last_version, 1, user)
        assert error.value.code == 'OFFER_NOT_AVAILABLE_FOR_LEADS'

    @db_session
    def test_create_addon_offer_not_available_for_lead(self):

        user = UserGetterService.get_by_username("super_admin@test.com")
        lead = ClientCreator.create_lead()
        offer = AddonOfferService.create(
            user,
            "OFFER 3",
            "OFFERTOTESTADDONS3",
            "15.56",
            AddOnCategory.get(name="Product"),
            AddOnType.lump_sum,
            available=True,
            pre_sales=False
        )
        with pytest.raises(Exception) as error:
            AddonService.create(None, offer.last_version, 1, user, lead=lead)
        assert error.value.code == 'OFFER_NOT_AVAILABLE_FOR_LEADS'

    @db_session
    def test_create_loan_addons_not_available(self, api_client, good_api_key):

        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key, offer_data={
            'code': "LOANADDONSNOTAVAILABLE",
            'allow_loan_addons': False
        }).contracts.select().first()
        offer = AddonOfferService.create(
            user,
            "OFFER 4",
            "OFFERTOTESTADDONS4",
            "15.56",
            AddOnCategory.get(name="Product"),
            AddOnType.loan,
            available=True,
            pre_sales=True
        )
        with pytest.raises(Exception) as error:
            AddonService.create(contract, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        assert 'The add-on offer OFFER 4 is not available for ADDONS TEST OFFER because it does not allow loan add-ons.' in str(error.value)

    @db_session
    def test_create_addons_restricted_entities(self, api_client, good_api_key):

        user = UserGetterService.get_by_username("super_admin@test.com")
        offer = AddonOfferService.create(
            user,
            "OFFER ENTITIES",
            "OFFER_ENTITIES",
            "15.56",
            None,
            AddOnType.loan,
            available=False,
            pre_sales=False,
            need_approval=True
        )

        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()
        lead = ClientCreator.create_lead()

        with pytest.raises(Exception) as error:
            addon = AddonService.create(contract, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        assert error.value.code == "OFFER_NOT_AVAILABLE_FOR_LEADS"
    
        with pytest.raises(Exception) as error:
            addon = AddonService.create(None, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead)
        assert error.value.code == "OFFER_NOT_AVAILABLE_FOR_LEADS"

        other_village = EditOperationalEntityService.add_from_data_and_user({
            'name': 'Other Village',
            'level': 0,
            'parent_id': lead.person.village.parent.id,
        }, user)
        flush()
        AddonOfferService.edit(user, offer, add_entities_allowed_for_contracts_ids=[other_village.id])
        assert [e.id for e in offer.entities_allowed_for_contracts] == [other_village.id]
        AddonOfferVersionService.edit(user, offer.last_version, available=True, pre_sales=True)

        addon = AddonService.create(contract, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        with pytest.raises(Exception) as error:
            AddonService.approve(addon, user)
        assert str(error.value) == f"Add-on Offer OFFER ENTITIES is not available in {contract.client.person.village.name}. "
    
        AddonOfferVersionService.edit(user, offer.last_version, pre_sales=False)
        with pytest.raises(Exception) as error:
            addon = AddonService.create(None, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead)
        assert error.value.code == "OFFER_NOT_AVAILABLE_FOR_LEADS"

        AddonOfferService.edit(user, offer, remove_entities_allowed_for_contracts_ids=[other_village.id],
            add_entities_allowed_for_leads_ids=[other_village.id])
        AddonOfferVersionService.edit(user, offer.last_version, available=False, pre_sales=True)


        with pytest.raises(Exception) as error:
            addon = AddonService.create(contract, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        assert error.value.code == f"Add-on Offer OFFER ENTITIES is not available in {lead.person.village.name}. "
    
        with pytest.raises(Exception) as error:
            addon = AddonService.create(None, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead)
        assert str(error.value) == f"Add-on Offer OFFER ENTITIES is not available in {lead.person.village.name}. "

        AddonOfferService.edit(user, offer, add_entities_allowed_for_contracts_ids=[contract.client.person.village.id],
            add_entities_allowed_for_leads_ids=[lead.person.village.id])
        AddonOfferVersionService.edit(user, offer.last_version, available=True, pre_sales=True)

        AddonService.create(contract, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)    
        lead_addon = AddonService.create(None, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead)

        AddonOfferService.edit(user, offer, remove_entities_allowed_for_contracts_ids=[lead.person.village.id])
        AddonOfferVersionService.edit(user, offer.last_version, available=False)

        with pytest.raises(Exception) as error:
            AddonService.approve(lead_addon, user)
        assert error.value.code == "OFFER_NOT_AVAILABLE_FOR_LEADS"
        AddonOfferService.edit(user, offer, add_entities_allowed_for_contracts_ids=[other_village.id])
        AddonOfferVersionService.edit(user, offer.last_version, available=True)
        with pytest.raises(Exception) as error:
            AddonService.approve(lead_addon, user)
        assert str(error.value) == f"Add-on Offer OFFER ENTITIES is not available in {lead.person.village.name}. "
        AddonOfferService.edit(user, offer, add_entities_allowed_for_contracts_ids=[lead.person.village.id])
        AddonOfferVersionService.edit(user, offer.last_version, available=True)
        AddonService.approve(lead_addon, user)
        

    @db_session
    def test_create_addons_restricted_categories(self, api_client, good_api_key):

        user = UserGetterService.get_by_username("super_admin@test.com")
        offer = AddonOfferService.create(
            user,
            "OFFER ALLOWED",
            "OFFER_ALLOWED",
            "15.56",
            AddOnCategory.get(name="Product"),
            AddOnType.loan,
            available=True,
            need_approval=True
        )

        offer2 = AddonOfferService.create(
            user,
            "OFFER NOT ALLOWED",
            "OFFER_NOT_ALLOWED",
            "15.56",
            None,
            AddOnType.loan,
            available=True,
            need_approval=True
        )

        offer_data1 = {
            "name": "OFFER RESTRICTED",
            "code": "OFFER_RESTRICTED",
            "add_allowed_addon_offer_categories_ids": [AddOnCategory.get(name="Product").id],
        }
        contract = ClientCreator.create(api_client, good_api_key, offer_data=offer_data1).contracts.select().first()
        lead1 = ClientCreator.create_lead(offer_data1)

        offer_data2 = {
            "name": "OFFER NOT RESTRICTED",
            "code": "OFFER_NOT_RESTRICTED",
        }
        contract2 = ClientCreator.create(api_client, good_api_key, offer_data=offer_data2).contracts.select().first()
        lead2 = ClientCreator.create_lead(offer_data2)


        assert contract.offer.addon_offer_categories_allowed.select().first().name == "Product"
        assert lead1.offer.addon_offer_categories_allowed.select().first().name == "Product"
        assert not contract2.offer.addon_offer_categories_allowed
        assert not lead2.offer.addon_offer_categories_allowed

        addon = AddonService.create(contract, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        AddonService.approve(addon, user)

        addon = AddonService.create(None, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead1)
        AddonService.approve(addon, user)

        with pytest.raises(Exception) as error:
            AddonService.create(contract, offer2.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        assert str(error.value) == "The add-on offer OFFER NOT ALLOWED is not available for the contract's offer. "
        with pytest.raises(Exception) as error:
            AddonService.create(None, offer2.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead1)
        assert str(error.value) == "The add-on offer OFFER NOT ALLOWED is not available for the contract's offer. "

        addon = AddonService.create(contract2, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        AddonService.approve(addon, user)

        addon = AddonService.create(None, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead2)
        AddonService.approve(addon, user)

        addon = AddonService.create(contract2, offer2.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        AddonService.approve(addon, user)

        addon = AddonService.create(None, offer2.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead2)
        AddonService.approve(addon, user)

        EditOfferService.edit_from_data_and_user(contract.offer, {
            "add_allowed_addon_offer_categories_ids": [AddOnCategory.get(name="Service").id],
            "remove_allowed_addon_offer_categories_ids": [AddOnCategory.get(name="Product").id]
        }, user)

        EditOfferService.edit_from_data_and_user(contract2.offer, {
            "add_allowed_addon_offer_categories_ids": [AddOnCategory.get(name="Product").id],
        }, user)

        assert contract.offer.addon_offer_categories_allowed.select().first().name == "Service"
        assert contract.offer.addon_offer_categories_allowed.count() == 1
        assert contract2.offer.addon_offer_categories_allowed.select().first().name == "Product"

        with pytest.raises(Exception) as error:
            AddonService.create(contract, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        assert str(error.value) == "The add-on offer OFFER ALLOWED is not available for the contract's offer. "

        with pytest.raises(Exception) as error:
            AddonService.create(None, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead1)
        assert str(error.value) == "The add-on offer OFFER ALLOWED is not available for the contract's offer. "

        with pytest.raises(Exception) as error:
            AddonService.create(contract, offer2.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        assert str(error.value) == "The add-on offer OFFER NOT ALLOWED is not available for the contract's offer. "

        with pytest.raises(Exception) as error:
            AddonService.create(None, offer2.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead1)
        assert str(error.value) == "The add-on offer OFFER NOT ALLOWED is not available for the contract's offer. "

        addon = AddonService.create(contract2, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        addon_lead = AddonService.create(None, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead2)

        with pytest.raises(Exception) as error:
            AddonService.create(contract2, offer2.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
        assert str(error.value) == "The add-on offer OFFER NOT ALLOWED is not available for the contract's offer. "

        with pytest.raises(Exception) as error:
            AddonService.create(None, offer2.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, lead=lead2)
        assert str(error.value) == "The add-on offer OFFER NOT ALLOWED is not available for the contract's offer. "
        
        EditOfferService.edit_from_data_and_user(contract2.offer, {
            "add_allowed_addon_offer_categories_ids": [AddOnCategory.get(name="Service").id],
            "remove_allowed_addon_offer_categories_ids": [AddOnCategory.get(name="Product").id],
        }, user)

        with pytest.raises(Exception) as error:
            AddonService.approve(addon, user)
        assert str(error.value) == "The add-on offer OFFER ALLOWED is not available for the contract's offer. "

        with pytest.raises(Exception) as error:
            AddonService.approve(addon_lead, user)
        assert str(error.value) == "The add-on offer OFFER ALLOWED is not available for the contract's offer. "


    @db_session
    def test_create_addon_loan_extension(self, api_client, good_api_key):

        user = UserGetterService.get_by_username("super_admin@test.com")

        # 90 days to pay after the creation
        contract = ClientCreator.create(api_client, good_api_key, offer_data={
            "code": "ADDONS_TEST_EXTENSION",
            "name": "ADDONS_TEST_EXTENSION",
            "type": "Loan",
            "downpayment": 10,
            "time_to_ownership_in_days": 100,
            "time_given_at_start_in_days": 10,
            "base_price_amount": 1,
            "base_price_time_in_days": 1
        }).contracts.select().first()

        offer = AddonOfferService.create(
            user,
            "OFFEREXTENSION",
            "OFFEREXTENSION",
            "1",
            AddOnCategory.get(name="Product"),
            AddOnType.loan,
            available=True
        )

        # 45 addons of value 1 to pay over the remaining 90 days, so an extra 0.5 per day
        addon = AddonService.create(contract, offer.last_version, 45, user, loan_mode=AddOnLoanExtensionMode.amount)

        assert contract.reference_price == 1.50

        ClientCreator.post_payment({
                "transaction_id": "TestPaymentIncreased",
                "sender_name": contract.client.full_name,
                "sender_msisdn": contract.client.person.contactPhone.number,
                "amount": "1.49",
                "memo": addon.reference
            }, api_client, good_api_key)

        assert contract.repayments.count() == 1 # downpayment
        assert contract.pending_amount == Decimal('1.49') # the whole amount should still be pending as we're below the minimum

    @db_session
    def test_delivering_purchasing_addon_triggers_activation_sms(self, api_client, good_api_key, monkeypatch):
        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()
        offer = AddonOfferService.create(
            user,
            "PURCHASING OFFER TEST",
            "PURCHASING_OFFER_TEST",
            "30",
            AddOnCategory.get(name="Purchasing"),
            AddOnType.lump_sum,
            available=True,
            need_approval=True,
            purchasing_addon=True
        )
        addon = AddonService.create(contract, offer.last_version, 1, user, delivered=False)
        activation_answers = [{'success': True, 'status': 'CONTRACT_PAYMENT_MADE'}]
        captured = {'generator_called': 0, 'messages': 0}

        def fake_activation_generator(related_contract, repayments):
            captured['generator_called'] += 1
            assert related_contract == contract
            assert len(repayments) == 1
            return activation_answers

        def fake_send_answer(answer, person, *args):
            captured['messages'] += 1
            assert answer == activation_answers
            assert person == contract.client.person

        monkeypatch.setattr(ReconciliationService, '_generate_activation_answer_if_possible', fake_activation_generator)
        monkeypatch.setattr(MessageService, 'send_answer_to_person', fake_send_answer)

        AddonService.approve(addon, user, auto_deliver=False)
        assert addon.delivered is False
        assert addon.repayments.count() == 1

        AddonService.set_delivery_status(addon, user, delivered=True)

        assert captured['generator_called'] == 1
        assert captured['messages'] == 1

    @db_session
    def test_approving_already_delivered_purchasing_addon_triggers_activation_sms(self, api_client, good_api_key, monkeypatch):
        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()
        offer = AddonOfferService.create(
            user,
            "PURCHASING OFFER TEST 2",
            "PURCHASING_OFFER_TEST_2",
            "30",
            AddOnCategory.get(name="Purchasing"),
            AddOnType.lump_sum,
            available=True,
            need_approval=True,
            purchasing_addon=True
        )
        addon = AddonService.create(contract, offer.last_version, 1, user, delivered=True)
        activation_answers = [{'success': True, 'status': 'CONTRACT_PAYMENT_MADE'}]
        captured = {'generator_called': 0, 'messages': 0}

        def fake_activation_generator(related_contract, repayments):
            captured['generator_called'] += 1
            assert related_contract == contract
            assert len(repayments) == 1
            return activation_answers

        def fake_send_answer(answer, person, *args):
            captured['messages'] += 1
            assert answer == activation_answers
            assert person == contract.client.person

        monkeypatch.setattr(ReconciliationService, '_generate_activation_answer_if_possible', fake_activation_generator)
        monkeypatch.setattr(MessageService, 'send_answer_to_person', fake_send_answer)

        AddonService.approve(addon, user, auto_deliver=True)

        assert addon.delivered is True
        assert addon.repayments.count() == 1
        assert captured['generator_called'] == 1
        assert captured['messages'] == 1

    @db_session
    def test_create_with_delivered_sets_delivery_date_to_now(self, api_client, good_api_key):
        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()
        offer = AddonOfferService.create(
            user,
            "DELIVERED ON CREATE OFFER",
            "DELIVERED_ON_CREATE_OFFER",
            "10",
            AddOnCategory.get(name="Purchasing"),
            AddOnType.lump_sum,
            available=True,
            need_approval=True,
            purchasing_addon=True
        )
        before = datetime.now().replace(microsecond=0)
        addon = AddonService.create(contract, offer.last_version, 1, user, delivered=True)
        after = datetime.now().replace(microsecond=0)

        assert addon.delivered is True
        assert addon.delivery_date is not None
        assert before <= addon.delivery_date.replace(microsecond=0) <= after
        assert addon.delivery_date != contract.start_time
        assert addon.delivery_date_with_default() == addon.delivery_date

    @db_session
    def test_delivery_date_with_default_does_not_fallback(self, api_client, good_api_key):
        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()
        offer = AddonOfferService.create(
            user,
            "NO DELIVERY DATE FALLBACK OFFER",
            "NO_DELIVERY_DATE_FALLBACK_OFFER",
            "10",
            AddOnCategory.get(name="Product"),
            AddOnType.lump_sum,
            available=True,
            need_approval=True
        )
        planned = datetime.now().replace(microsecond=0)
        addon = AddonService.create(
            contract, offer.last_version, 1, user, delivered=False, planned_delivery_date=planned
        )
        AddonService.set_delivery_status(addon, user, delivered=True, registering=True)

        assert addon.delivered is True
        assert addon.delivery_date is None
        assert addon.planned_delivery_date.replace(microsecond=0) == planned
        assert addon.delivery_date_with_default() is None

    @db_session
    def test_delivering_purchasing_addon_on_lump_sum_contract_does_not_crash(
        self, api_client, good_api_key, super_admin_user, monkeypatch
    ):
        user = super_admin_user()
        lump_sum_offer = CreateOfferService.add_from_data_and_user({
            "code": "LUMP_SUM_PURCHASING_ADDON_TEST",
            "name": "Lump Sum Purchasing Addon Test",
            "type": OfferType.lump_sum,
            "base_price_amount_lump_sum": 100000,
            "family": 'Home',
            "in_use_for_new_leads": "True",
            "can_be_approved_and_registered": "True"
        }, user)
        contract = ClientCreator.create(
            api_client,
            good_api_key,
            offer_data={
                "name": lump_sum_offer.name,
                "code": lump_sum_offer.code,
                "type": lump_sum_offer.type,
                "credit_unit": lump_sum_offer.credit_unit,
                "base_price_amount": lump_sum_offer.base_price_amount,
                "base_price_credit_in_units": lump_sum_offer.base_price_credit,
                "free_credit_at_start_usage_based": lump_sum_offer.free_credit_at_start,
                "family": lump_sum_offer.family,
                "downpayment": lump_sum_offer.registration_fee
            }
        ).contracts.select().first()
        assert contract.status == ContractStatus.completed
        assert not contract.loan

        addon_offer = AddonOfferService.create(
            user,
            "PURCHASING OFFER LUMP SUM CONTRACT",
            "PURCHASING_OFFER_LUMP_SUM_CONTRACT",
            "30",
            AddOnCategory.get(name="Purchasing"),
            AddOnType.lump_sum,
            available=True,
            need_approval=True,
            purchasing_addon=True
        )
        addon = AddonService.create(contract, addon_offer.last_version, 1, user, delivered=False)
        captured_messages = []

        def fake_send_answer(answer, person, *args):
            captured_messages.append((answer, person))

        monkeypatch.setattr(MessageService, 'send_answer_to_person', fake_send_answer)

        AddonService.approve(addon, user, auto_deliver=True)

        assert addon.delivered is True
        assert addon.repayments.count() == 1
        assert captured_messages
        answer, person = captured_messages[0]
        assert person == contract.client.person
        assert answer[0]['success'] is True
        assert 'weeks_paid' not in answer[0]

    @db_session
    def test_edit_applies_all_patch_parameters_together(self, api_client, good_api_key):
        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()
        offer = AddonOfferService.create(
            user,
            "PATCH ALL PARAMS OFFER",
            "PATCH_ALL_PARAMS_OFFER",
            "15.56",
            AddOnCategory.get(name="Product"),
            AddOnType.lump_sum,
            available=True,
            need_approval=True
        )
        addon = AddonService.create(contract, offer.last_version, 1, user, delivered=False, note='')
        planned = datetime.now().replace(microsecond=0)

        AddonService.edit_from_data_and_user(addon, {
            'approved': 'true',
            'delivered': 'true',
            'note': 'automation note',
            'planned_delivery_date': planned.isoformat(),
            'quantity_sold': 2
        }, user)

        assert addon.sale_approved_by == user
        assert addon.delivered is True
        assert addon.note == 'automation note'
        assert addon.planned_delivery_date.replace(microsecond=0) == planned
        assert addon.quantity_sold == Decimal(2)

        loan_offer = AddonOfferService.create(
            user,
            "PATCH LOAN MODE OFFER",
            "PATCH_LOAN_MODE_OFFER",
            "10",
            AddOnCategory.get(name="Product"),
            AddOnType.loan,
            available=True,
            need_approval=True
        )
        loan_addon = AddonService.create(
            contract, loan_offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount, delivered=False
        )
        AddonService.edit_from_data_and_user(loan_addon, {
            'loan_mode': AddOnLoanExtensionMode.duration
        }, user)
        assert loan_addon.loan_mode == AddOnLoanExtensionMode.duration

    @staticmethod
    def _create_completed_loan_extension_setup(api_client, good_api_key, user, code, base_price_amount):
        contract = ClientCreator.create(api_client, good_api_key, offer_data={
            "code": code,
            "name": code,
            "type": "Loan",
            "base_price_amount": 1,
            "base_price_time_in_days": 1,
        }).contracts.select().first()
        contract.offer.base_price_amount_can_be_negative = True
        contract.offer.base_price_amount = base_price_amount
        contract.status = ContractStatus.completed
        contract.end_time = datetime.now()
        flush()

        def create_offer(suffix, loan_mode):
            return AddonOfferService.create(
                user, f"{code} {suffix}", f"{code}_{suffix}", "10", AddOnCategory.get(name="Product"),
                AddOnType.loan, available=True, need_approval=True, loan_mode=loan_mode
            )

        return (
            contract,
            create_offer("DURATION", AddOnLoanExtensionMode.duration),
            create_offer("AMOUNT", AddOnLoanExtensionMode.amount),
            create_offer("BOTH", ''),
        )

    @db_session
    def test_completed_loan_with_reference_price_only_accepts_duration_extensions(self, api_client, good_api_key):
        user = UserGetterService.get_by_username("super_admin@test.com")
        contract, duration_offer, amount_offer, both_offer = self._create_completed_loan_extension_setup(
            api_client, good_api_key, user, "COMPLETED_LOAN_WITH_PRICE", 1
        )
        assert contract.reference_price == 1
        assert not contract.is_completed_empty_loan

        listed_offers = {v.offer for v in AddonOfferVersionGetterService.get_filtered_objects(user, for_contract=contract)}
        assert duration_offer in listed_offers
        assert both_offer in listed_offers
        assert amount_offer not in listed_offers

        formatted = AddonOfferGetterService.formatted_addon_offer_list([both_offer], for_contract=contract)
        assert formatted[both_offer.version_for_sales.id]['duration']
        assert not formatted[both_offer.version_for_sales.id]['amount']

        assert AddonService.create(contract, duration_offer.last_version, 1, user).loan_mode == AddOnLoanExtensionMode.duration
        assert AddonService.create(contract, both_offer.last_version, 1, user).loan_mode == AddOnLoanExtensionMode.duration
        assert AddonService.create(contract, amount_offer.last_version, 1, user).loan_mode == AddOnLoanExtensionMode.duration

        for offer in [amount_offer, both_offer]:
            with pytest.raises(Exception) as error:
                AddonService.create(contract, offer.last_version, 1, user, loan_mode=AddOnLoanExtensionMode.amount)
            assert 'cannot be extended by reference pricing change' in str(error.value)

    @db_session
    def test_completed_empty_loan_only_accepts_reference_pricing_extensions(self, api_client, good_api_key):
        user = UserGetterService.get_by_username("super_admin@test.com")
        contract, duration_offer, amount_offer, both_offer = self._create_completed_loan_extension_setup(
            api_client, good_api_key, user, "COMPLETED_EMPTY_LOAN", 0
        )
        assert contract.reference_price == 0
        assert contract.is_completed_empty_loan

        listed_offers = {v.offer for v in AddonOfferVersionGetterService.get_filtered_objects(user, for_contract=contract)}
        assert amount_offer in listed_offers
        assert both_offer in listed_offers
        assert duration_offer not in listed_offers

        formatted = AddonOfferGetterService.formatted_addon_offer_list([both_offer], for_contract=contract)
        assert formatted[both_offer.version_for_sales.id]['amount']
        assert not formatted[both_offer.version_for_sales.id]['duration']

        assert AddonService.create(contract, amount_offer.last_version, 1, user).loan_mode == AddOnLoanExtensionMode.amount
        assert AddonService.create(contract, both_offer.last_version, 1, user).loan_mode == AddOnLoanExtensionMode.amount
    @db_session
    def test_create_lumpsum_addon_without_collecting_cash(self, api_client, good_api_key):
        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()
        contract.status = ContractStatus.completed
        contract.end_time = datetime.now()
        offer = AddonOfferService.create(
            user,
            "LUMPSUM NO CASH",
            "LUMPSUM_NO_CASH",
            "10",
            AddOnCategory.get(name="Product"),
            AddOnType.lump_sum,
            available=True,
            need_approval=False
        )

        addon = AddonService.add_from_data_and_user({
            'contract_reference': contract.reference,
            'offer_version_id': offer.last_version.id,
            'quantity_sold': 1,
            'cash_collection_agent': None,
            'note': 'Pay later by mobile money'
        }, user)

        assert addon.contract == contract
        assert addon.total_amount == Decimal(10)
        assert addon.already_paid == 0
        assert addon.sale_approved_by == user
        assert not addon.cached_paid

    @db_session
    def test_create_lumpsum_addon_while_collecting_cash(self, api_client, good_api_key):
        user = UserGetterService.get_by_username("super_admin@test.com")
        contract = ClientCreator.create(api_client, good_api_key).contracts.select().first()
        contract.status = ContractStatus.completed
        contract.end_time = datetime.now()
        offer = AddonOfferService.create(
            user,
            "LUMPSUM WITH CASH",
            "LUMPSUM_WITH_CASH",
            "10",
            AddOnCategory.get(name="Product"),
            AddOnType.lump_sum,
            available=True,
            need_approval=False
        )

        addon = AddonService.add_from_data_and_user({
            'contract_reference': contract.reference,
            'offer_version_id': offer.last_version.id,
            'quantity_sold': 1,
            'cash_collection_agent': user.id,
            'note': 'Cash collected now'
        }, user)

        assert addon.contract == contract
        assert addon.total_amount == Decimal(10)
        assert addon.already_paid == Decimal(10)
        assert addon.cached_paid

