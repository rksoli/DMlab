from datetime import date, timedelta
from decimal import Decimal
from random import Random

from .models import Invoice, Supplier

SUPPLIER_PROFILES = (
    ("CH", "CHF", "Motion Systems"),
    ("CH", "CHF", "Precision Tools"),
    ("DE", "EUR", "Industrial Components"),
    ("IT", "EUR", "Packaging Equipment"),
    ("GB", "GBP", "Control Systems"),
    ("GB", "GBP", "Test Instruments"),
    ("US", "USD", "Electronic Components"),
    ("US", "USD", "Pneumatic Supplies"),
)
NAME_PREFIXES = ("Alder", "Cedar", "Granite", "Juniper", "Maple", "River", "Stone", "Tamarack")
INVOICES_PER_SUPPLIER = 8


def generate_sample(seed: int, reference_date: date) -> tuple[list[Supplier], list[Invoice]]:
    rng = Random(seed)
    suppliers = []
    invoices = []
    for supplier_id, (country, currency, business) in enumerate(SUPPLIER_PROFILES, start=1):
        suppliers.append(
            Supplier(
                supplier_id=supplier_id,
                name=f"{rng.choice(NAME_PREFIXES)} {business}",
                country_code=country,
            )
        )
        for _ in range(INVOICES_PER_SUPPLIER):
            issue_date = reference_date - timedelta(days=rng.randint(1, 75))
            due_date = issue_date + timedelta(days=rng.choice((15, 30, 45, 60)))
            invoices.append(
                Invoice(
                    invoice_id=len(invoices) + 1,
                    supplier_id=supplier_id,
                    currency_code=currency,
                    amount=Decimal(rng.randint(50_000, 5_000_000)).scaleb(-2),
                    issue_date=issue_date,
                    due_date=due_date,
                    status="paid" if rng.randrange(4) == 0 else "open",
                )
            )
    return suppliers, invoices
