from django.db import models


class VisitorType(models.TextChoices):
    """Visitor types from PRD 3.5. The selection is stored in the visitor's browser,
    not on the server; it is only recorded alongside an enquiry."""

    CONSUMER = "consumer", "Consumer"
    CONSULTANT = "consultant", "Consultant"
    RETAILER = "retailer", "Retailer"
    PROJECT_PARTNER = "project_partner", "Project Partner"
    INDUSTRIAL_PARTNER = "industrial_partner", "Industrial Partner"
