from django import template

from ..services import send_event_reminders
from ..views import badge_progress, week_streak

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


@register.inclusion_tag("badge_grid.html")
def user_badges(user):
    badges = badge_progress(user)
    earned = [badge for badge in badges if badge["earned"]]
    return {"badges": earned, "earned_count": len(earned), "total_count": len(badges)}
