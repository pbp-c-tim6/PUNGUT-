from django import template
from django.utils import timezone

register = template.Library()


@register.filter
def relative_time_id(value):
    """Format datetime as concise Indonesian relative time matching Mobile."""
    if not value:
        return ""
    now = timezone.now()
    if timezone.is_naive(value) and timezone.is_aware(now):
        value = timezone.make_aware(value, timezone.get_current_timezone())
    diff = now - value
    seconds = int(diff.total_seconds())
    if seconds < 60:
        return "Baru saja"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} menit lalu"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} jam lalu"
    days = diff.days
    if days < 7:
        return f"{days} hari lalu"
    if days < 30:
        return f"{days // 7} minggu lalu"
    if days < 365:
        return f"{days // 30} bulan lalu"
    return f"{days // 365} tahun lalu"
