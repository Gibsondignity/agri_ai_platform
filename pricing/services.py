import numpy as np
import pandas as pd
from decimal import Decimal
from django.db.models import Avg, Max, Min
from django.db.models import Q

from .models import AIInferenceLog, MarketPriceHistory, PriceData, PriceSuggestion



def compute_price_summary(limit=180):
    data = list(
        PriceData.objects.values(
            "product_name",
            "category",
            "market_location",
            "date_recorded",
            "average_price",
            "minimum_price",
            "maximum_price",
        )[:limit]
    )

    if not data:
        return {
            "overall_mean": 0,
            "overall_std": 0,
            "trend": "No data",
            "top_products": [],
        }

    frame = pd.DataFrame(data)
    frame["average_price"] = frame["average_price"].astype(float)

    overall_mean = float(np.mean(frame["average_price"]))
    overall_std = float(np.std(frame["average_price"]))

    by_product = (
        frame.groupby("product_name", as_index=False)["average_price"]
        .mean()
        .sort_values("average_price", ascending=False)
        .head(5)
    )

    trend = "Stable"
    if len(frame) > 10:
        ordered = frame.sort_values("date_recorded")
        first_half = ordered["average_price"].iloc[: len(ordered) // 2].mean()
        second_half = ordered["average_price"].iloc[len(ordered) // 2 :].mean()
        if second_half > first_half * 1.05:
            trend = "Rising"
        elif second_half < first_half * 0.95:
            trend = "Falling"

    return {
        "overall_mean": round(overall_mean, 2),
        "overall_std": round(overall_std, 2),
        "trend": trend,
        "top_products": [
            {
                "name": row["product_name"],
                "mean_price": round(float(row["average_price"]), 2),
            }
            for _, row in by_product.iterrows()
        ],
    }


def _build_price_dataframe(queryset):
    data = list(
        queryset.values(
            "product_name",
            "category",
            "market_location",
            "minimum_price",
            "maximum_price",
            "average_price",
            "date_recorded",
        )
    )
    if not data:
        return None

    frame = pd.DataFrame(data)
    frame[["minimum_price", "maximum_price", "average_price"]] = frame[["minimum_price", "maximum_price", "average_price"]].astype(float)
    return frame


def _normalize_text(value):
    return (value or "").strip().lower()


def _tokenize_product_name(product_name):
    tokens = []
    for token in (product_name or "").replace("-", " ").replace("/", " ").split():
        clean = token.strip().lower()
        if len(clean) > 2:
            tokens.append(clean)
    return tokens[:4]


def _product_query(product_name):
    clean_name = (product_name or "").strip()
    tokens = _tokenize_product_name(clean_name)
    if not clean_name:
        return Q()

    query = Q(product_name__icontains=clean_name)
    for token in tokens:
        query |= Q(product_name__icontains=token)
    return query


def _category_query(category):
    clean_category = (category or "").strip()
    if not clean_category:
        return Q()
    normalized = clean_category.replace("_", " ").replace("-", " ")
    return Q(category__iexact=clean_category) | Q(category__icontains=normalized)


def _location_query(location):
    clean_location = (location or "").strip()
    if not clean_location:
        return Q()

    query = Q(market_location__icontains=clean_location)
    city_token = clean_location.split(",", 1)[0].strip()
    if city_token and city_token.lower() != clean_location.lower():
        query |= Q(market_location__icontains=city_token)
    return query


def _find_best_match_queryset(product_name, category, location):
    product_q = _product_query(product_name)
    category_q = _category_query(category)
    location_q = _location_query(location)
    has_product = bool((product_name or "").strip())
    has_category = bool((category or "").strip())
    has_location = bool((location or "").strip())

    candidates = [
        ("product+category+location", product_q & category_q & location_q, has_product and has_category and has_location),
        ("product+category", product_q & category_q, has_product and has_category),
        ("product+location", product_q & location_q, has_product and has_location),
        ("product_only", product_q, has_product),
        ("category+location", category_q & location_q, has_category and has_location),
        ("category_only", category_q, has_category),
        ("location_only", location_q, has_location),
    ]

    for strategy, query, enabled in candidates:
        if not enabled:
            continue
        qs = PriceData.objects.filter(query).order_by("-date_recorded")
        if qs.exists():
            return qs, strategy

    return PriceData.objects.none(), "no_data"


def compare_listed_price(listed_price, suggested_min, suggested_max):
    if suggested_min is None or suggested_max is None:
        return {
            "code": "no_data",
            "label": "No Data Available",
            "tone": "slate",
        }

    listed_value = float(listed_price)
    if listed_value < float(suggested_min):
        return {
            "code": "below_market",
            "label": "Below Market",
            "tone": "amber",
        }
    if listed_value > float(suggested_max):
        return {
            "code": "above_market",
            "label": "Above Market",
            "tone": "rose",
        }
    return {
        "code": "within_market",
        "label": "Within Market",
        "tone": "emerald",
    }


def calculate_price_range(product_name, category=None, location=None, limit=400):
    queryset, strategy = _find_best_match_queryset(product_name, category, location)
    queryset = queryset[:limit]
    frame = _build_price_dataframe(queryset)

    if frame is None or frame.empty:
        return {
            "has_data": False,
            "matching_strategy": strategy,
            "records_used": 0,
            "historical_min_price": None,
            "historical_max_price": None,
            "historical_average_price": None,
            "historical_median_price": None,
            "suggested_min_price": None,
            "suggested_max_price": None,
            "market_location_used": (location or "").strip(),
            "date_range_start": None,
            "date_range_end": None,
            "historical_records": [],
        }

    average_series = frame["average_price"].to_numpy(dtype=float)
    historical_min = float(np.min(frame["minimum_price"]))
    historical_max = float(np.max(frame["maximum_price"]))
    historical_avg = float(np.mean(average_series))
    historical_median = float(np.median(average_series))

    if len(frame) >= 4:
        q1, q3 = np.percentile(average_series, [25, 75])
        suggested_min = float(max(historical_min, q1))
        suggested_max = float(min(historical_max, q3))
    else:
        std_dev = float(np.std(average_series)) if len(frame) > 1 else 0.0
        suggested_min = float(max(historical_min, historical_avg - std_dev))
        suggested_max = float(min(historical_max, historical_avg + std_dev))

    if suggested_min > suggested_max:
        suggested_min = historical_min
        suggested_max = historical_max

    frame["date_recorded"] = pd.to_datetime(frame["date_recorded"])
    date_start = frame["date_recorded"].min().date()
    date_end = frame["date_recorded"].max().date()

    location_used = ""
    if not frame["market_location"].empty:
        mode_series = frame["market_location"].mode(dropna=True)
        if not mode_series.empty:
            location_used = str(mode_series.iloc[0])

    records_frame = frame.sort_values("date_recorded", ascending=False).copy()
    records_frame["date_recorded"] = records_frame["date_recorded"].dt.date

    return {
        "has_data": True,
        "matching_strategy": strategy,
        "records_used": int(len(frame)),
        "historical_min_price": round(historical_min, 2),
        "historical_max_price": round(historical_max, 2),
        "historical_average_price": round(historical_avg, 2),
        "historical_median_price": round(historical_median, 2),
        "suggested_min_price": round(suggested_min, 2),
        "suggested_max_price": round(suggested_max, 2),
        "market_location_used": location_used or (location or "").strip(),
        "date_range_start": date_start,
        "date_range_end": date_end,
        "historical_records": records_frame.to_dict("records"),
    }


def get_price_intelligence_for_product(product, persist=False):
    product_name = (getattr(product, "title", "") or "").strip()
    category = getattr(product, "category", "")
    location = getattr(product, "location", "")

    intelligence = calculate_price_range(product_name=product_name, category=category, location=location)
    listed_price = float(getattr(product, "price_per_unit", 0) or 0)

    if not intelligence["has_data"]:
        status = compare_listed_price(listed_price, None, None)
        explanation = (
            f"No historical market data matched '{product_name}' in the available dataset, "
            "so no AI price recommendation could be generated yet."
        )
        intelligence.update(
            {
                "listed_price": round(listed_price, 2),
                "status": status,
                "explanation": explanation,
                "suggestion": None,
            }
        )
        return intelligence

    status = compare_listed_price(
        listed_price,
        intelligence["suggested_min_price"],
        intelligence["suggested_max_price"],
    )

    date_start = intelligence["date_range_start"]
    date_end = intelligence["date_range_end"]
    location_used = intelligence["market_location_used"] or "the selected market"
    explanation = (
        f"Based on {intelligence['records_used']} historical market records for {product_name} in {location_used} "
        f"from {date_start:%Y-%m-%d} to {date_end:%Y-%m-%d}, the suggested price range is "
        f"GHS {intelligence['suggested_min_price']} to GHS {intelligence['suggested_max_price']} per unit. "
        f"The farmer's listed price is {status['label'].lower()}."
    )

    intelligence.update(
        {
            "listed_price": round(listed_price, 2),
            "status": status,
            "explanation": explanation,
            "suggestion": None,
        }
    )

    if not persist:
        return intelligence

    suggestion, _ = PriceSuggestion.objects.update_or_create(
        product=product,
        defaults={
            "suggested_minimum_price": intelligence["suggested_min_price"],
            "suggested_maximum_price": intelligence["suggested_max_price"],
            "average_market_price": intelligence["historical_average_price"],
            "explanation": explanation,
        },
    )
    intelligence["suggestion"] = suggestion

    confidence = round(min(0.98, 0.30 + (intelligence["records_used"] / 260.0)), 2)
    AIInferenceLog.objects.create(
        feature_name=AIInferenceLog.Feature.PRICE_SUGGESTION,
        listing=product,
        product_name=product_name,
        category=category,
        input_snapshot={
            "product_name": product_name,
            "category": category,
            "market_location": location,
            "matching_strategy": intelligence["matching_strategy"],
        },
        output_snapshot={
            "historical_min_price": intelligence["historical_min_price"],
            "historical_max_price": intelligence["historical_max_price"],
            "historical_average_price": intelligence["historical_average_price"],
            "historical_median_price": intelligence["historical_median_price"],
            "suggested_minimum_price": intelligence["suggested_min_price"],
            "suggested_maximum_price": intelligence["suggested_max_price"],
            "average_market_price": intelligence["historical_average_price"],
            "status": intelligence["status"]["label"],
            "market_location_used": intelligence["market_location_used"],
            "date_range_start": str(intelligence["date_range_start"]),
            "date_range_end": str(intelligence["date_range_end"]),
            "explanation": explanation,
        },
        sample_size=intelligence["records_used"],
        confidence_score=Decimal(str(confidence)),
        algorithm_version="v1.1-market-range-intelligence",
    )
    return intelligence


def generate_price_suggestion(product):
    intelligence = get_price_intelligence_for_product(product, persist=True)
    return intelligence.get("suggestion")


def get_suggested_price_range(produce_name):
    produce_name = (produce_name or "").strip()
    if not produce_name:
        return None

    intelligence = calculate_price_range(product_name=produce_name)
    if not intelligence["has_data"]:
        return None

    return {
        "min_price": intelligence["suggested_min_price"],
        "max_price": intelligence["suggested_max_price"],
        "avg_price": intelligence["historical_average_price"],
        "sample_size": intelligence["records_used"],
        "median_price": intelligence["historical_median_price"],
        "market_location": intelligence["market_location_used"],
        "date_start": intelligence["date_range_start"],
        "date_end": intelligence["date_range_end"],
        "status": compare_listed_price(intelligence["historical_average_price"], intelligence["suggested_min_price"], intelligence["suggested_max_price"]),
    }


def build_admin_price_intelligence_report():
    from marketplace.models import ProduceListing

    listing_rows = []
    listings = ProduceListing.objects.select_related("farmer").all()
    for listing in listings:
        intelligence = get_price_intelligence_for_product(listing, persist=False)
        suggested_mid = None
        if intelligence["has_data"]:
            suggested_mid = round(
                (intelligence["suggested_min_price"] + intelligence["suggested_max_price"]) / 2,
                2,
            )
        listing_rows.append(
            {
                "listing": listing,
                "intelligence": intelligence,
                "status": intelligence["status"]["label"],
                "category": listing.get_category_display(),
                "suggested_mid": suggested_mid,
            }
        )

    frame = pd.DataFrame(
        [
            {
                "status": row["status"],
                "category": row["category"],
                "suggested_mid": row["suggested_mid"],
                "has_data": row["intelligence"]["has_data"],
            }
            for row in listing_rows
        ]
    )

    if frame.empty:
        status_counts = {
            "below_market": 0,
            "within_market": 0,
            "above_market": 0,
            "no_data": 0,
        }
        category_average = []
    else:
        counts = frame["status"].value_counts().to_dict()
        status_counts = {
            "below_market": int(counts.get("Below Market", 0)),
            "within_market": int(counts.get("Within Market", 0)),
            "above_market": int(counts.get("Above Market", 0)),
            "no_data": int(counts.get("No Data Available", 0)),
        }

        category_frame = frame[(frame["has_data"] == True) & frame["suggested_mid"].notna()].copy()
        if category_frame.empty:
            category_average = []
        else:
            grouped = (
                category_frame.groupby("category", as_index=False)["suggested_mid"]
                .mean()
                .sort_values("suggested_mid", ascending=False)
            )
            category_average = [
                {
                    "category": row["category"],
                    "average_suggested_price": round(float(row["suggested_mid"]), 2),
                }
                for _, row in grouped.iterrows()
            ]

    price_records = list(PriceData.objects.values("date_recorded", "average_price", "market_location"))
    trend_series = []
    location_high = None
    location_low = None
    if price_records:
        price_frame = pd.DataFrame(price_records)
        price_frame["average_price"] = price_frame["average_price"].astype(float)
        price_frame["date_recorded"] = pd.to_datetime(price_frame["date_recorded"])

        monthly = (
            price_frame.set_index("date_recorded")
            .resample("ME")["average_price"]
            .mean()
            .reset_index()
        )
        trend_series = [
            {
                "month": row["date_recorded"].strftime("%b %Y"),
                "average_price": round(float(row["average_price"]), 2),
            }
            for _, row in monthly.iterrows()
        ]

        location_grouped = (
            price_frame.groupby("market_location", as_index=False)["average_price"]
            .mean()
            .sort_values("average_price", ascending=False)
        )
        if not location_grouped.empty:
            top_row = location_grouped.iloc[0]
            low_row = location_grouped.iloc[-1]
            location_high = {
                "market_location": top_row["market_location"],
                "average_price": round(float(top_row["average_price"]), 2),
            }
            location_low = {
                "market_location": low_row["market_location"],
                "average_price": round(float(low_row["average_price"]), 2),
            }

    products_no_data = [
        {
            "title": row["listing"].title,
            "category": row["listing"].get_category_display(),
            "location": row["listing"].location,
        }
        for row in listing_rows
        if not row["intelligence"]["has_data"]
    ]

    return {
        "status_counts": status_counts,
        "category_average_suggestions": category_average,
        "trend_series": trend_series,
        "location_high": location_high,
        "location_low": location_low,
        "products_no_data": products_no_data,
        "listing_rows": listing_rows,
    }
