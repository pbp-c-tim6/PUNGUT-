from django.db.models import Count, Sum

from apps.events.models import LocationReport


def verified_reports():
    return LocationReport.objects.filter(
        cleanup_status='cleaned',
        verification_status='verified',
        collected_weight_kg__gt=0,
    )


def verified_waste_leaders(since=None, neighborhood=None):
    """Return individual report contributors ranked by verified collected kilograms.

    Each LocationReport is the sole weight attribution record. Optional event links
    are references only; event totals must not be summed again into this ranking.
    Equal totals share a competition rank (1, 1, 3), with username as display order.
    """
    reports = verified_reports()
    if since is not None:
        reports = reports.filter(created_at__date__gte=since)
    if neighborhood:
        reports = reports.filter(reporter__neighborhood__iexact=neighborhood)

    totals = (
        reports
        .values(
            'reporter_id',
            'reporter__username',
            'reporter__display_name',
            'reporter__first_name',
            'reporter__last_name',
        )
        .annotate(total_kg=Sum('collected_weight_kg'), contribution_count=Count('pk'))
        .order_by('-total_kg', 'reporter__username')
    )

    leaders = []
    previous_total = None
    rank = 0
    for position, row in enumerate(totals, start=1):
        if row['total_kg'] != previous_total:
            rank = position
            previous_total = row['total_kg']
        display_name = (
            row['reporter__display_name']
            or ' '.join(filter(None, [
                row['reporter__first_name'],
                row['reporter__last_name'],
            ]))
            or row['reporter__username']
        )
        leaders.append(
            {
                'user_id': row['reporter_id'],
                'name': display_name,
                'username': row['reporter__username'],
                'total_kg': row['total_kg'],
                'contribution_count': row['contribution_count'],
                'rank': rank,
            }
        )
    return leaders
