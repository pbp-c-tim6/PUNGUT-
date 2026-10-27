from django.contrib.auth import get_user_model
from django.db.models.signals import m2m_changed, post_save, pre_save
from django.dispatch import receiver
from django.urls import reverse

from apps.accounts.models import Follow
from apps.activity.models import Comment
from apps.events.models import Event, LocationReport

from .models import Notification


def _name(user):
    return user.display_name or user.username


@receiver(post_save, sender=Follow)
def notify_new_follower(sender, instance, created, **kwargs):
    if not created or instance.follower_id == instance.following_id:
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
        if user.pk != event.creator_id
    ])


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
