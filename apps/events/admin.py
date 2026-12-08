from django.contrib import admin, messages
from django.utils import timezone

from .models import Event, LocationReport


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('title', 'creator', 'location_name', 'event_date', 'quota', 'is_archived')
    list_filter = ('is_archived', 'event_date', 'creator')
    search_fields = ('title', 'location_name', 'creator__username')
    actions = ('archive_selected_events',)

    @admin.action(description='Arsipkan event terpilih (hapus dari daftar publik)')
    def archive_selected_events(self, request, queryset):
        updated = queryset.update(is_archived=True)
        self.message_user(request, f'{updated} event berhasil diarsipkan.')


@admin.register(LocationReport)
class LocationReportAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'reporter',
        'category',
        'urgency',
        'cleanup_status',
        'collected_weight_kg',
        'verification_status',
        'created_at',
    )
    list_filter = (
        'category',
        'urgency',
        'cleanup_status',
        'verification_status',
        'created_at',
    )
    search_fields = ('title', 'location_name', 'description', 'reporter__username')
    readonly_fields = ('created_at', 'updated_at', 'reviewed_at', 'reviewed_by')
    fieldsets = (
        ('Laporan', {
            'fields': (
                'reporter',
                'title',
                'location_name',
                'description',
                'category',
                'urgency',
                'latitude',
                'longitude',
                'photo_file',
                'photo',
                'event',
            ),
        }),
        ('Hasil clean-up', {
            'fields': (
                'cleanup_status',
                'collected_weight_kg',
                'cleanup_notes',
            ),
        }),
        ('Verifikasi kontribusi', {
            'fields': (
                'verification_status',
                'reviewed_at',
                'reviewed_by',
            ),
        }),
        ('Waktu', {'fields': ('created_at', 'updated_at')}),
    )

    def save_model(self, request, obj, form, change):
        if obj.verification_status in {'verified', 'rejected'}:
            if obj.reporter_id == request.user.pk:
                obj.verification_status = 'pending'
                obj.reviewed_at = None
                obj.reviewed_by = None
                self.message_user(
                    request,
                    'Kontributor tidak dapat memverifikasi laporannya sendiri.',
                    messages.ERROR,
                )
            else:
                obj.reviewed_at = timezone.now()
                obj.reviewed_by = request.user
        else:
            obj.reviewed_at = None
            obj.reviewed_by = None
        super().save_model(request, obj, form, change)
