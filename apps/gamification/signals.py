from django.contrib.auth import get_user_model
from django.db.models.signals import m2m_changed, post_save, pre_save
from django.dispatch import receiver
from django.urls import reverse

from apps.accounts.models import Follow
from apps.accounts.models import notification_preference_enabled
from apps.activity.models import ActivityLog, Comment
from apps.events.models import Event, EventComment, LocationReport

from .models import Notification


def _name(user):
    return user.display_name or user.username


@receiver(post_save, sender=Follow)
def notify_new_follower(sender, instance, created, **kwargs):
    if (
        not created
        or instance.follower_id == instance.following_id
        or not notification_preference_enabled(instance.following, "notify_new_followers")
    ):
        return
    Notification.objects.create(
        recipient=instance.following,
        category="community",
        title="Pengikut Baru",
        message=f"{_name(instance.follower)} mulai mengikuti aktivitasmu.",
    )


@receiver(post_save, sender=Comment)
def notify_comment(sender, instance, created, **kwargs):
    if not created:
        return
    activity = instance.activity
    url = reverse("apps.activity:activity_detail", args=[activity.pk])
    title = activity.title or "postinganmu"
    if instance.parent_id:
        recipient = instance.parent.user
        heading = "Balasan Komentar"
        message = f"{_name(instance.user)} membalas komentarmu di {title}."
    else:
        recipient = activity.user
        heading = "Komentar Baru"
        message = f"{_name(instance.user)} mengomentari {title}."
    if recipient.pk == instance.user_id:
        return
    if not notification_preference_enabled(recipient, "notify_comments"):
        return
    Notification.objects.create(
        recipient=recipient,
        category="community",
        title=heading,
        message=message,
        url=url,
    )


@receiver(m2m_changed, sender=Event.participants.through)
def notify_event_join(sender, instance, action, pk_set, **kwargs):
    if action != "post_add" or not pk_set:
        return
    if kwargs["reverse"]:
        pairs = [(event, instance) for event in Event.objects.filter(pk__in=pk_set)]
    else:
        pairs = [(instance, user) for user in get_user_model().objects.filter(pk__in=pk_set)]
    Notification.objects.bulk_create([
        Notification(
            recipient_id=event.creator_id,
            category="event",
            title="Peserta Baru",
            message=f"{_name(user)} bergabung di event {event.title}.",
            url=reverse("events:event_detail", args=[event.pk]),
        )
        for event, user in pairs
        if (
            user.pk != event.creator_id
            and notification_preference_enabled(event.creator, "notify_event_activity")
        )
    ])


@receiver(pre_save, sender=Event)
def remember_event_status(sender, instance, **kwargs):
    instance._previous_status = (
        Event.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
    )


@receiver(post_save, sender=Event)
def notify_followers_new_event(sender, instance, **kwargs):
    if instance.status != "published" or getattr(instance, "_previous_status", None) == "published":
        return
    url = reverse("events:event_detail", args=[instance.pk])
    message = f"{_name(instance.creator)} membuat event baru: {instance.title}."
    Notification.objects.bulk_create([
        Notification(recipient_id=follower_id, category="event", title="Event Baru", message=message, url=url)
        for follower_id in Follow.objects.filter(following_id=instance.creator_id).values_list("follower_id", flat=True)
        if notification_preference_enabled(
            get_user_model().objects.get(pk=follower_id),
            "notify_event_activity",
        )
    ])


@receiver(post_save, sender=EventComment)
def notify_event_comment(sender, instance, created, **kwargs):
    event = instance.event
    if not created or instance.user_id == event.creator_id:
        return
    if not notification_preference_enabled(event.creator, "notify_comments"):
        return
    Notification.objects.create(
        recipient_id=event.creator_id,
        category="event",
        title="Komentar Event",
        message=f"{_name(instance.user)} mengomentari event {event.title}.",
        url=reverse("events:event_detail", args=[event.pk]),
    )


@receiver(pre_save, sender=ActivityLog)
def remember_activity_status(sender, instance, **kwargs):
    instance._previous_verification_status = (
        ActivityLog.objects.filter(pk=instance.pk)
        .values_list("verification_status", flat=True)
        .first()
    )


@receiver(post_save, sender=ActivityLog)
def notify_activity_review(sender, instance, created, **kwargs):
    status = instance.verification_status
    if status == getattr(instance, "_previous_verification_status", None) or not instance.event_id:
        return
    event = instance.event
    url = reverse("apps.activity:activity_detail", args=[instance.pk])
    title = instance.title or "aktivitas"
    if status == "pending" and instance.user_id != event.creator_id:
        if not notification_preference_enabled(event.creator, "notify_event_activity"):
            return
        Notification.objects.create(
            recipient_id=event.creator_id,
            category="event",
            title="Aktivitas Menunggu Verifikasi",
            message=f"{_name(instance.user)} mengirim {title} di event {event.title}.",
            url=url,
        )
    elif status in ("verified", "rejected") and not created:
        if not notification_preference_enabled(instance.user, "notify_activity_reviews"):
            return
        verified = status == "verified"
        Notification.objects.create(
            recipient_id=instance.user_id,
            category="event",
            title="Aktivitas Diverifikasi" if verified else "Aktivitas Ditolak",
            message=(
                f"{title.capitalize()} di event {event.title} diverifikasi. {instance.waste_collected:g} kg tercatat di leaderboard."
                if verified and instance.waste_collected
                else f"{title.capitalize()} di event {event.title} {'diverifikasi' if verified else 'ditolak'} oleh penyelenggara."
            ),
            url=url,
        )


@receiver(pre_save, sender=LocationReport)
def remember_verification_status(sender, instance, **kwargs):
    instance._previous_verification_status = (
        LocationReport.objects.filter(pk=instance.pk)
        .values_list("verification_status", flat=True)
        .first()
    )


@receiver(post_save, sender=LocationReport)
def notify_report_review(sender, instance, **kwargs):
    status = instance.verification_status
    if status not in ("verified", "rejected"):
        return
    if status == getattr(instance, "_previous_verification_status", None):
        return
    if not notification_preference_enabled(instance.reporter, "notify_report_reviews"):
        return
    title = instance.title or "kamu"
    if status == "verified":
        heading = "Laporan Diverifikasi"
        message = f"Laporan {title} diverifikasi. {instance.collected_weight_kg} kg tercatat di leaderboard."
    else:
        heading = "Laporan Ditolak"
        message = f"Laporan {title} ditolak oleh admin."
    Notification.objects.create(
        recipient=instance.reporter,
        category="report",
        title=heading,
        message=message,
        url=reverse("events:report_detail", args=[instance.pk]),
    )
