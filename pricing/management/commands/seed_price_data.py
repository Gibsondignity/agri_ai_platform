from datetime import date, timedelta

from django.core.management.base import BaseCommand

from pricing.models import PriceData


SAMPLE_PRODUCTS = [
    {"product_name": "Tomatoes", "category": "vegetables", "base": 132.0},
    {"product_name": "Onions", "category": "vegetables", "base": 118.0},
    {"product_name": "Maize", "category": "cereals", "base": 165.0},
    {"product_name": "Rice", "category": "cereals", "base": 210.0},
    {"product_name": "Pepper", "category": "vegetables", "base": 148.0},
    {"product_name": "Cassava", "category": "tubers", "base": 98.0},
    {"product_name": "Yam", "category": "tubers", "base": 182.0},
    {"product_name": "Plantain", "category": "fruits", "base": 120.0},
    {"product_name": "Garden eggs", "category": "vegetables", "base": 136.0},
    {"product_name": "Cabbage", "category": "vegetables", "base": 108.0},
]

SAMPLE_LOCATIONS = [
    "Accra",
    "Kumasi",
    "Tamale",
    "Techiman",
    "Cape Coast",
    "Takoradi",
]

LOCATION_MULTIPLIER = {
    "Accra": 1.08,
    "Kumasi": 1.02,
    "Tamale": 0.96,
    "Techiman": 1.00,
    "Cape Coast": 1.04,
    "Takoradi": 1.01,
}


class Command(BaseCommand):
    help = "Seed realistic historical price data for AI price intelligence demos"

    def add_arguments(self, parser):
        parser.add_argument("--months", type=int, default=6, help="Number of months of historical records to create")

    def handle(self, *args, **options):
        months = max(options["months"], 3)
        created = 0
        updated = 0

        today = date.today().replace(day=1)
        month_starts = [today - timedelta(days=30 * offset) for offset in range(months)]

        for product in SAMPLE_PRODUCTS:
            for location in SAMPLE_LOCATIONS:
                location_factor = LOCATION_MULTIPLIER.get(location, 1.0)
                for index, month_start in enumerate(month_starts):
                    trend_factor = 1 + ((months - index) * 0.008)
                    seasonal_factor = 1 + (((index % 4) - 1.5) * 0.02)
                    avg_price = product["base"] * location_factor * trend_factor * seasonal_factor
                    min_price = avg_price * 0.88
                    max_price = avg_price * 1.12
                    date_recorded = month_start.replace(day=15)

                    _, was_created = PriceData.objects.update_or_create(
                        product_name=product["product_name"],
                        category=product["category"],
                        market_location=location,
                        date_recorded=date_recorded,
                        defaults={
                            "minimum_price": round(min_price, 2),
                            "maximum_price": round(max_price, 2),
                            "average_price": round(avg_price, 2),
                        },
                    )
                    if was_created:
                        created += 1
                    else:
                        updated += 1

        self.stdout.write(self.style.SUCCESS(f"Seed completed. Created: {created}, Updated: {updated}"))
