

from datetime import datetime
from decimal import Decimal
from pony.orm import db_session
from payg_loan_system.contracts.services.contract_metric_service import ExpectedRepaymentTable
from shared.helpers.client_creator import ClientCreator


class TestContractPaymentPlanning:

    def test_expected_repayment_table_zero_maximum_completes(self):
        now = datetime(2026, 1, 1)
        table = ExpectedRepaymentTable(Decimal('0.00'))
        assert table.completed is True

        table.add_point(now, Decimal('10.00'))
        assert table.points == []
        assert table.total == Decimal('0')

    def test_expected_repayment_table_maximum_drops_to_zero(self):
        now = datetime(2026, 1, 1)
        table = ExpectedRepaymentTable(Decimal('300.00'))
        table.add_point(now, Decimal('300.00'))
        assert table.completed is True

        table.maximum = Decimal('0.00')
        assert table.completed is False

        table.add_point(now, Decimal('10.00'))
        assert table.total == Decimal('0.00')
        assert table.completed is True

    def test_expected_repayment_table_none_maximum_is_unlimited(self):
        now = datetime(2026, 1, 1)
        table = ExpectedRepaymentTable(None)
        assert table.completed is False

        table.add_point(now, Decimal('10.00'))
        assert table.total == Decimal('10.00')
        assert table.completed is False

    @db_session
    def test_contract_payment_planning(self, api_client, good_api_key):

        client = ClientCreator.create(api_client, good_api_key, offer_data={
            "code": "TESTPAYMENTPANNING",
            "name": "TESTPAYMENTPANNING",
            "type": "Loan",
            "downpayment": 10,
            "time_to_ownership_in_days": 10,
            "time_given_at_start_in_days": 1,
            "base_price_amount": 1,
            "raw_unit_cost": '',
            "family": 'Home',
            "base_price_time_in_days": 1,
            "automatic_unlock_code_sending": "True",
            "in_use_for_new_leads": "True",
            "can_be_approved_and_registered": "True"
        })
        contract = client.contracts.select().first()
        table = contract.get_expected_payments_table()
        
        assert sum([row[1] for row in table]) == 19 == table[-1][2] == table[-1][4]
        assert len(table) == 10
