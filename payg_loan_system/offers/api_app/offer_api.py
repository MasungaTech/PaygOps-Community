from payg_loan_system.offers.models import Offer
from shared.api_helpers.base_api_class_all import BaseAPIResourceAll
from shared.api_helpers.base_api_class_individual import BaseAPIResourceIndividual
from payg_loan_system.offers.services.create_offer_service import CreateOfferService
from payg_loan_system.offers.services.list_offer_service import ListOfferService
from payg_loan_system.offers.services.edit_offer_service import EditOfferService
from payg_loan_system.offers.services.delete_offer_service import DeleteOfferService


class AllOffersResource(BaseAPIResourceAll):

    LIST_SERVICE = ListOfferService
    ADD_SERVICE = CreateOfferService
    LIST_PERMISSION = 'ViewOffers'
    ADD_PERMISSION = 'AddOffers'
    USE_PARENT_MODEL = False

    MODEL = Offer
    TAG = 'Offers'
    ALLOWED_API_CALLER = ["post"]
    EXTRA_LIST_PARAMS = {
        'search': {
            'in': 'query',
            'name': 'search',
            'schema': {
                'type': 'string',
            },
            'example': 'Home Loan',
            'allowEmptyValue': True,
            'description': 'Allows for filtering offers by name, code, or id'
        },
    }

class IndividualOfferResource(BaseAPIResourceIndividual):

    GET_SERVICE = ListOfferService
    EDIT_SERVICE = EditOfferService
    DELETE_SERVICE = DeleteOfferService
    GET_PERMISSION = 'ViewOffers'
    EDIT_PERMISSION = 'EditOffers'
    DELETE_PERMISSION = 'EditOffers'
    OBJECT_NAME = 'Offer'


    EDIT_DESCRIPTION = (
        'Edit an existing offer in place, without creating a new version. '
        'This is the bulk action for changing existing offers; use Bulk Add Offers '
        'only to create offers or new versions. '
        'For bulk editing, include the required id column and only the fields to change '
        '(for example, id and notes). Omitted columns are left unchanged. '
        'An offer is considered used once it is linked to a lead, client contract, '
        'offer change, or a child offer version. Before the offer is used, '
        'pricing terms can be changed. Once used, downpayment, base price, '
        'discounts, credits, time to ownership, payment frequency and payment day '
        'cannot be changed in place; those values are ignored, so create a new version instead. '
        'Minimum payment and maximum extension remain editable for loan/time-based offers '
        'where supported. For usage-based offers, device type is also only editable before '
        'the offer is used. Other fields such as name, code, notes, availability flags, '
        'and eligibility restrictions can still be edited on used offers. '
        'A default offer with code TDO cannot be edited.'
    )
    ALLOWED_API_CALLER = ['post']

    MODEL = Offer
    USE_PARENT_MODEL = False
    TAG = 'Offers'
