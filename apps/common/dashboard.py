"""Numbers and lists for the admin dashboard (templates/admin/index.html).

Every block is built only when the signed-in user may view that model, so a viewer or editor
never sees counts or names from screens their role does not open (e.g. career applications).
"""
from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.urls import reverse
from django.utils import timezone

from apps.common.charts import HALF, area_chart, bar_rows, donut, with_colors

RECENT_LIMIT = 8
CHART_DAYS = 30
SUBSCRIBER_WEEKS = 12
TOP_ROWS = 8
# one colour per kind of request, the same in the tooltip text order and the legend
KIND_COLORS = {
    "Product enquiries": "#e10613",
    "Contact enquiries": "#252525",
    "Meeting requests": "#8a8580",
    "Job applications": "#f4a3a8",
}
# Every status of every kind of request, grouped for the status donut.
STATUS_GROUPS = {
    "new": "New", "contacted": "In progress", "link_shared": "In progress",
    "closed": "Done", "completed": "Done", "cancelled": "Cancelled",
}
GROUP_COLORS = {"New": "#e10613", "In progress": "#252525", "Done": "#c9c4be", "Cancelled": "#f4a3a8"}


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
                # product enquiries only; the other forms do not ask for them
                "location": getattr(obj, "location", ""), "sqft": getattr(obj, "sqft", ""),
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
        tiles.append({"label": "Draft newsletters", "value": drafts,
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
    kinds = [(ProductEnquiry, "Product enquiries"), (ContactEnquiry, "Contact enquiries"),
             (MeetingRequest, "Meeting requests"), (CareerApplication, "Job applications")]
    kinds = [(model, name) for model, name in kinds if _can(user, model)]

    # 1. requests per day: one smooth area for the total, the split by kind in each day's tooltip
    if kinds:
        days = [today - timedelta(days=CHART_DAYS - 1 - i) for i in range(CHART_DAYS)]
        series = [(name, _per_day(model.objects.all(), days)) for model, name in kinds]
        totals = [sum(values[i] for _, values in series) for i in range(len(days))]
        tips = []
        for i, d in enumerate(days):
            split = ", ".join(f"{values[i]} {name.lower()}" for name, values in series if values[i])
            tips.append(f"{d:%a %d %b}: {totals[i]} request{'s' if totals[i] != 1 else ''}"
                        + (f" ({split})" if split else ""))
        charts["requests"] = {
            "svg": area_chart([f"{d:%d %b}" for d in days], totals, tips=tips, title="Requests per day",
                              gid="requests"),
            "legend": [{"name": name, "color": KIND_COLORS[name], "total": sum(values)} for name, values in series],
            "total": sum(totals),
            "busiest": max(totals) if totals else 0,
        }

    # 2 & 3. where the active products sit
    if _can(user, Product):
        active = Product.objects.filter(is_active=True)
        by_cat = (active.values("category_id", "category__name").annotate(n=Count("id"))
                  .order_by("-n", "category__name"))
        slices = with_colors([
            {"label": r["category__name"], "value": r["n"],
             "url": _url(Product, query=f"is_active__exact=1&category__id__exact={r['category_id']}")}
            for r in by_cat])
        total_active = sum(s["value"] for s in slices)
        charts["by_category"] = {
            "svg": donut(slices, total_active, "products", title="Active products by category"),
            "legend": [{**s, "pct": round(100 * s["value"] / total_active) if total_active else 0} for s in slices],
            "total": total_active,
        }
        by_brand = (active.values("brand_id", "brand__name").annotate(n=Count("id"))
                    .order_by("-n", "brand__name")[:TOP_ROWS])
        charts["by_brand"] = bar_rows([
            {"label": r["brand__name"] or "No brand", "value": r["n"],
             "url": _url(Product, query="is_active__exact=1&" + (
                 f"brand__id__exact={r['brand_id']}" if r["brand_id"] else "brand__isnull=True"))}
            for r in by_brand])

    # 4. where all requests stand: one donut (New / In progress / Done / Cancelled), split by kind below
    if kinds:
        groups = dict.fromkeys(GROUP_COLORS, 0)
        breakdown = []
        for model, name in kinds:
            counts = dict(model.objects.values_list("status").annotate(n=Count("id")))
            for value, n in counts.items():
                groups[STATUS_GROUPS.get(value, "In progress")] += n
            breakdown.append({
                "name": name, "total": sum(counts.values()),
                "steps": [{"label": label, "value": counts.get(value, 0),
                           "color": GROUP_COLORS[STATUS_GROUPS.get(value, "In progress")],
                           "url": _url(model, query=f"status__exact={value}")}
                          for value, label in model._meta.get_field("status").choices],
            })
        total = sum(groups.values())
        slices = [{"label": g, "value": n, "color": GROUP_COLORS[g]} for g, n in groups.items()]
        charts["status"] = {
            "svg": donut(slices, total, "requests", title="Request status"),
            "legend": [{**s, "pct": round(100 * s["value"] / total) if total else 0} for s in slices],
            "breakdown": breakdown,
        }

    # 5. confirmed subscribers at the end of each week
    if _can(user, Subscriber):
        week_ends = [today - timedelta(weeks=SUBSCRIBER_WEEKS - 1 - i) for i in range(SUBSCRIBER_WEEKS)]
        values = [Subscriber.objects.filter(confirmed_at__date__lte=end)
                  .exclude(unsubscribed_at__date__lte=end).count() for end in week_ends]
        charts["subscribers"] = {
            "svg": area_chart([f"{d:%d %b}" for d in week_ends], values, color="#252525", label_every=3,
                              tips=[f"Week to {d:%d %b}: {v} confirmed" for d, v in zip(week_ends, values, strict=True)],
                              title="Confirmed subscribers", W=HALF, gid="subscribers"),
            "now": values[-1], "change": values[-1] - values[0],
        }
    return charts
