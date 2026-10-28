from django import template

from ..services import send_event_reminders
from ..views import week_streak

register = template.Library()


@register.simple_tag
def user_streak(user):
    if not user.is_authenticated:
        return None
    return week_streak(user)


@register.simple_tag
def unread_notifications(user):
    if not user.is_authenticated:
        return 0
    send_event_reminders(user)
    return user.notifications.filter(is_read=False).count()
