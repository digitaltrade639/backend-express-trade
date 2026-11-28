from django.db import models


class VisitorType(models.TextChoices):
    """Visitor types from PRD 3.5. The selection is stored in the visitor's browser,
    not on the server; it is only recorded alongside an enquiry."""

    CUSTOMER = "customer", "Customer"
    RETAILER = "retailer", "Retailer"
    TRADER = "trader", "Trader"
    DISTRIBUTOR = "distributor", "Distributor"
    PREMIUM_RETAILER = "premium_retailer", "Premium Retailer"
