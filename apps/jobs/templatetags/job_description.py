from django import template
from django.utils.safestring import mark_safe

from apps.jobs.descriptions import clean_description

register = template.Library()


@register.filter
def safe_job_description(html):
    return mark_safe(clean_description(html))
