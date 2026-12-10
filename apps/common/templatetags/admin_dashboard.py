from django import template

from apps.common.dashboard import build_dashboard

register = template.Library()


@register.simple_tag(takes_context=True)
def admin_dashboard(context):
    """{% admin_dashboard as dash %}: numbers for the admin home page, limited to what the user may view."""
    return build_dashboard(context["request"].user)
