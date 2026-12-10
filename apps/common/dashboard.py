"""Numbers and lists for the admin dashboard (templates/admin/index.html).

Every block is built only when the signed-in user may view that model, so a viewer or editor
never sees counts or names from screens their role does not open (e.g. career applications).
"""
from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from apps.common.charts import bar_rows, column_chart, line_chart

RECENT_LIMIT = 8
CHART_DAYS = 30
SUBSCRIBER_WEEKS = 12
TOP_ROWS = 8
# one colour per kind of request, the same in the chart and its legend
KIND_COLORS = {
    "Product enquiries": "#e10613",
    "Contact enquiries": "#252525",
    "Meeting requests": "#8a8580",
    "Job applications": "#f4a3a8",
}


def _url(model, view="changelist", query="", args=None):
    meta = model._meta
    url = reverse(f"admin:{meta.app_label}_{meta.model_name}_{view}", args=args)
    return f"{url}?{query}" if query else url


def _can(user, model, action="view"):
    meta = model._meta
    return user.has_perm(f"{meta.app_label}.{action}_{meta.model_name}")


def build_dashboard(user):
    from apps.careers.models import CareerApplication, JobOpening
    from apps.catalog.models import Brand, Category, Product
    from apps.enquiries.models import ContactEnquiry, MeetingRequest, ProductEnquiry
    from apps.newsletter.models import Campaign, Subscriber

    tiles, recent = [], []
    now = timezone.now()

    # ---- catalogue -----------------------------------------------------------------------
    if _can(user, Product):
        p = Product.objects.aggregate(
            total=Count("id", distinct=True),
            active=Count("id", filter=Q(is_active=True), distinct=True),
            featured=Count("id", filter=Q(is_active=True, is_featured=True), distinct=True),
            ambiance=Count("id", filter=Q(is_active=True, is_ambiance=True), distinct=True),
        )
        tiles.append({
            "label": "Products", "value": p["total"], "url": _url(Product),
            "parts": [
                {"text": f'{p["active"]} active', "url": _url(Product, query="is_active__exact=1")},
                {"text": f'{p["featured"]} featured', "url": _url(Product, query="is_featured__exact=1")},
                {"text": f'{p["ambiance"]} ambiance', "url": _url(Product, query="is_ambiance__exact=1")},
            ],
        })
    if _can(user, Brand) or _can(user, Category):
        parts = []
        if _can(user, Brand):
            parts.append({"text": f"{Brand.objects.filter(is_active=True).count()} brands", "url": _url(Brand)})
        if _can(user, Category):
            top = Category.objects.filter(is_active=True, parent__isnull=True).count()
            sub = Category.objects.filter(is_active=True, parent__isnull=False).count()
            parts.append({"text": f"{top} categories · {sub} subcategories", "url": _url(Category)})
        tiles.append({"label": "Catalogue", "value": None, "url": None, "parts": parts})

    # ---- enquiries, meetings, applications: "new" means nobody has picked it up yet -------
    inbox = [
        (ProductEnquiry, "Product enquiry", "status", ProductEnquiry.Status.NEW,
         lambda o: o.product_name),
        (ContactEnquiry, "Contact enquiry", "status", ContactEnquiry.Status.NEW,
         lambda o: (o.message or "")[:80]),
        (MeetingRequest, "Meeting request", "status", MeetingRequest.MeetingStatus.NEW,
         lambda o: f"{o.get_meeting_type_display()}"
                   + (f" · {timezone.localtime(o.preferred_at):%d %b, %H:%M}" if o.preferred_at else "")),
        (CareerApplication, "Job application", "status", CareerApplication.Status.NEW,
         lambda o: o.job_title or "General application"),
    ]
    new_parts, new_total = [], 0
    for model, label, field, new_value, detail in inbox:
        if not _can(user, model):
            continue
        new_count = model.objects.filter(**{field: new_value}).count()
        new_total += new_count
        new_parts.append({"text": f"{new_count} {model._meta.verbose_name_plural.lower()}",
                          "url": _url(model, query=f"{field}__exact={new_value}")})
        for obj in model.objects.order_by("-created_at")[:RECENT_LIMIT]:
            recent.append({
                "kind": label, "name": obj.name, "detail": detail(obj),
                "status": obj.get_status_display(), "is_new": getattr(obj, field) == new_value,
                "created_at": obj.created_at, "url": _url(model, "change", args=[obj.pk]),
            })
    if new_parts:
        tiles.insert(0, {"label": "New enquiries & requests", "value": new_total, "url": None,
                         "parts": new_parts, "highlight": new_total > 0})

    if _can(user, MeetingRequest):
        upcoming = MeetingRequest.objects.filter(
            preferred_at__gte=now,
            status__in=[MeetingRequest.MeetingStatus.NEW, MeetingRequest.MeetingStatus.LINK_SHARED],
        ).count()
        tiles.append({"label": "Upcoming meetings", "value": upcoming,
                      "url": _url(MeetingRequest), "parts": []})

    if _can(user, JobOpening):
        tiles.append({"label": "Open positions", "value": JobOpening.objects.filter(is_active=True).count(),
                      "url": _url(JobOpening, query="is_active__exact=1"), "parts": []})

    # ---- newsletter ------------------------------------------------------------------------
    if _can(user, Subscriber):
        s = Subscriber.objects.aggregate(
            active=Count("id", filter=Q(confirmed_at__isnull=False, unsubscribed_at__isnull=True)),
            pending=Count("id", filter=Q(confirmed_at__isnull=True, unsubscribed_at__isnull=True)),
        )
        tiles.append({"label": "Subscribers", "value": s["active"], "url": _url(Subscriber),
                      "parts": [{"text": f'{s["pending"]} waiting to confirm', "url": _url(Subscriber)}]})
    if _can(user, Campaign):
        drafts = Campaign.objects.filter(status=Campaign.Status.DRAFT).count()
        tiles.append({"label": "Draft campaigns", "value": drafts,
                      "url": _url(Campaign, query="status__exact=draft"), "parts": []})

    recent.sort(key=lambda r: r["created_at"], reverse=True)
    return {"tiles": tiles, "recent": recent[:RECENT_LIMIT], "show_recent": bool(new_parts),
            "charts": build_charts(user)}


def _per_day(qs, days):
    counts = {row["day"]: row["n"] for row in qs.filter(created_at__date__gte=days[0])
              .annotate(day=TruncDate("created_at")).values("day").annotate(n=Count("id"))}
    return [counts.get(d, 0) for d in days]


def build_charts(user):
    from apps.careers.models import CareerApplication
    from apps.catalog.models import Product
    from apps.enquiries.models import ContactEnquiry, MeetingRequest, ProductEnquiry
    from apps.newsletter.models import Subscriber

    charts = {}
    today = timezone.localdate()

    # 1. requests per day, stacked by kind
    days = [today - timedelta(days=CHART_DAYS - 1 - i) for i in range(CHART_DAYS)]
    kinds = [(ProductEnquiry, "Product enquiries"), (ContactEnquiry, "Contact enquiries"),
             (MeetingRequest, "Meeting requests"), (CareerApplication, "Job applications")]
    series = [{"name": name, "color": KIND_COLORS[name], "values": _per_day(model.objects.all(), days)}
              for model, name in kinds if _can(user, model)]
    if series:
        charts["requests"] = {
            "svg": column_chart([f"{d:%d %b}" for d in days], series, title="Requests per day"),
            "legend": [{"name": s["name"], "color": s["color"], "total": sum(s["values"])} for s in series],
            "total": sum(sum(s["values"]) for s in series),
        }

    # 2 & 3. where the active products sit
    if _can(user, Product):
        active = Product.objects.filter(is_active=True)
        by_cat = (active.values("category_id", "category__name").annotate(n=Count("id")).order_by("-n", "category__name")[:TOP_ROWS])
        charts["by_category"] = bar_rows([
            {"label": r["category__name"], "value": r["n"],
             "url": _url(Product, query=f"is_active__exact=1&category__id__exact={r['category_id']}")}
            for r in by_cat])
        by_brand = (active.values("brand_id", "brand__name").annotate(n=Count("id"))
                    .order_by("-n", "brand__name")[:TOP_ROWS])
        charts["by_brand"] = bar_rows([
            {"label": r["brand__name"] or "No brand", "value": r["n"],
             "url": _url(Product, query="is_active__exact=1&" + (
                 f"brand__id__exact={r['brand_id']}" if r["brand_id"] else "brand__isnull=True"))}
            for r in by_brand])

    # 4. how far each kind of request has got (new -> contacted/link shared -> closed/completed)
    pipeline = []
    for model, name in kinds:
        if not _can(user, model):
            continue
        counts = dict(model.objects.values_list("status").annotate(n=Count("id")))
        total = sum(counts.values())
        steps = [{"label": label, "value": counts.get(value, 0),
                  "pct": round(100 * counts.get(value, 0) / total, 1) if total else 0,
                  "url": _url(model, query=f"status__exact={value}"), "tone": i}
                 for i, (value, label) in enumerate(model._meta.get_field("status").choices)]
        pipeline.append({"name": name, "total": total, "steps": steps})
    if pipeline:
        charts["pipeline"] = pipeline

    # 5. confirmed subscribers at the end of each week
    if _can(user, Subscriber):
        week_ends = [today - timedelta(weeks=SUBSCRIBER_WEEKS - 1 - i) for i in range(SUBSCRIBER_WEEKS)]
        values = []
        for end in week_ends:
            values.append(Subscriber.objects.filter(confirmed_at__date__lte=end).exclude(
                unsubscribed_at__date__lte=end).count())
        charts["subscribers"] = {
            "svg": line_chart([f"{d:%d %b}" for d in week_ends], values, title="Confirmed subscribers"),
            "now": values[-1], "change": values[-1] - values[0],
        }
    return charts
