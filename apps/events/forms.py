from datetime import datetime
from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import Event, LocationReport

# mengatur input dan validasi data
class EventForm(forms.ModelForm):
    event_day = forms.DateField(
        label='Tanggal',
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    start_time = forms.TimeField(
        label='Jam Mulai',
        widget=forms.TimeInput(attrs={'type': 'time'}),
    )
    end_time = forms.TimeField(
        label='Jam Selesai',
        required=False,
        widget=forms.TimeInput(attrs={'type': 'time'}),
    )

    class Meta:
        model = Event
        fields = [
            'title',
            'description',
            'location_name',
            'latitude',
            'longitude',
            'quota',
            'category',
            'organizer_notes',
            'cover_image',
        ]
        widgets = {
            'title': forms.TextInput(attrs={
                'placeholder': 'Contoh: Sampah plastik di tepi pantai',
            }),
            'location_name': forms.TextInput(attrs={
                'placeholder': 'Pantai Utara, Jakarta Timur',
                'autocomplete': 'street-address',
            }),
            'latitude': forms.HiddenInput(),
            'longitude': forms.HiddenInput(),
            'description': forms.Textarea(attrs={
                'rows': 4,
                'placeholder': 'Jelaskan kondisi sampah atau bahaya di lokasi ini...',
            }),
            'organizer_notes': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, editable_fields=None, **kwargs):
        super().__init__(*args, **kwargs)
        if editable_fields is not None:
            self.fields = {
                name: field
                for name, field in self.fields.items()
                if name in editable_fields
            }

        is_draft = (
            'save_draft' in self.data
            or (
                self.instance.pk
                and self.instance.status == 'draft'
                and 'publish' not in self.data
            )
        )
        if is_draft:
            for name in (
                'title',
                'description',
                'event_day',
                'start_time',
                'location_name',
                'quota',
                'category',
            ):
                if name in self.fields:
                    self.fields[name].required = False
        else:
            for name in (
                'title',
                'description',
                'event_day',
                'start_time',
                'location_name',
                'quota',
                'category',
            ):
                if name in self.fields:
                    self.fields[name].required = True
        for name in ('latitude', 'longitude'):
            if name in self.fields:
                self.fields[name].required = False
        if self.instance and self.instance.pk and self.instance.event_date:
            local_date = timezone.localtime(self.instance.event_date)
            self.initial.setdefault('event_day', local_date.date())
            self.initial.setdefault(
                'start_time',
                local_date.time().replace(second=0, microsecond=0),
            )
            if self.instance.event_end:
                self.initial.setdefault(
                    'end_time',
                    timezone.localtime(self.instance.event_end).time().replace(
                        second=0,
                        microsecond=0,
                    ),
                )

    def clean(self):
        cleaned = super().clean()
        event_day, start, end = (
            cleaned.get('event_day'),
            cleaned.get('start_time'),
            cleaned.get('end_time'),
        )
        if event_day and start:
            proposed_start = timezone.make_aware(
                datetime.combine(event_day, start),
                timezone.get_current_timezone(),
            )
            previous_start = self.instance.event_date if self.instance.pk else None
            start_changed = previous_start is None or proposed_start != previous_start
            publishing_draft = (
                self.instance.pk
                and self.instance.status == 'draft'
                and 'publish' in self.data
            )
            is_draft = (
                'save_draft' in self.data
                or (
                    self.instance.pk
                    and self.instance.status == 'draft'
                    and 'publish' not in self.data
                )
            )
            if (
                not is_draft
                and (start_changed or publishing_draft)
                and proposed_start <= timezone.now()
            ):
                self.add_error(
                    'event_day',
                    'Tanggal dan jam event harus di masa depan.',
                )
            if end and end <= start:
                self.add_error('end_time', 'Jam selesai harus setelah jam mulai.')

        latitude = cleaned.get('latitude')
        longitude = cleaned.get('longitude')
        if (latitude is None) != (longitude is None):
            message = (
                'Pilih titik lokasi pada peta agar latitude dan longitude terisi bersama.'
            )
            self.add_error('latitude', message)
            self.add_error('longitude', message)
        if latitude is not None and not Decimal('-90') <= latitude <= Decimal('90'):
            self.add_error('latitude', 'Latitude harus berada di antara -90 dan 90.')
        if longitude is not None and not Decimal('-180') <= longitude <= Decimal('180'):
            self.add_error('longitude', 'Longitude harus berada di antara -180 dan 180.')

        quota = cleaned.get('quota')
        if (
            self.instance.pk
            and quota is not None
            and quota < self.instance.participants.count()
        ):
            self.add_error(
                'quota',
                'Kuota tidak boleh lebih kecil daripada jumlah peserta yang sudah bergabung.',
            )
        return cleaned

    def clean_cover_image(self):
        image = self.cleaned_data.get('cover_image')
        if image:
            allowed = {'image/jpeg', 'image/png', 'image/webp'}
            if image.content_type not in allowed or image.size > 5 * 1024 * 1024:
                raise forms.ValidationError(
                    'Unggah JPG, PNG, atau WebP dengan ukuran maksimal 5 MB.'
                )
        return image

    def save(self, commit=True):
        event = super().save(commit=False)
        if 'event_day' in self.fields and 'start_time' in self.fields:
            event_day = self.cleaned_data.get('event_day')
            start_time = self.cleaned_data.get('start_time')
            event.event_date = (
                timezone.make_aware(
                    datetime.combine(event_day, start_time),
                    timezone.get_current_timezone(),
                )
                if event_day and start_time
                else None
            )

            if 'end_time' in self.fields:
                end_time = self.cleaned_data.get('end_time')
                event.event_end = (
                    timezone.make_aware(
                        datetime.combine(event_day, end_time),
                        timezone.get_current_timezone(),
                    )
                    if event_day and end_time
                    else None
                )

        if 'quota' in self.cleaned_data:
            event.quota = self.cleaned_data.get('quota') or 10
        if 'category' in self.cleaned_data:
            event.category = self.cleaned_data.get('category') or 'other'
        if commit:
            event.save()
            self.save_m2m()
        return event


class LocationReportForm(forms.ModelForm):
    submission_key = forms.UUIDField(widget=forms.HiddenInput())

    class Meta:
        model = LocationReport
        fields = [
            'title',
            'location_name',
            'description',
            'category',
            'urgency',
            'latitude',
            'longitude',
            'photo_file',
            'cleanup_status',
            'collected_weight_kg',
            'cleanup_notes',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
            'latitude': forms.HiddenInput(),
            'longitude': forms.HiddenInput(),
            'category': forms.HiddenInput(),
            'urgency': forms.HiddenInput(),
            'cleanup_status': forms.HiddenInput(),
            'collected_weight_kg': forms.NumberInput(attrs={
                'step': '0.01',
                'min': '0.01',
                'inputmode': 'decimal',
            }),
            'cleanup_notes': forms.Textarea(attrs={'rows': 3}),
            'photo_file': forms.FileInput(attrs={'accept': 'image/jpeg,image/png'}),
        }

    def __init__(self, *args, **kwargs):
        instance = kwargs.get('instance')
        if instance and instance.pk and instance.verification_status != 'pending':
            instance.verification_status = 'pending'
            instance.reviewed_at = None
            instance.reviewed_by = None
        super().__init__(*args, **kwargs)
        self.fields['description'].required = False
        self.fields['title'].required = True
        self.fields['location_name'].required = True
        self.fields['latitude'].required = False
        self.fields['longitude'].required = False
        self.fields['photo_file'].required = False
        self.fields['collected_weight_kg'].required = False
        self.fields['cleanup_notes'].required = False
        self.fields['submission_key'].required = True
        if not self.is_bound:
            self.fields['cleanup_status'].initial = 'reported'
            self.fields['category'].initial = 'mixed'
            self.fields['urgency'].initial = 'medium'

    def clean(self):
        cleaned = super().clean()
        lat, lon = cleaned.get('latitude'), cleaned.get('longitude')
        if (lat is None) != (lon is None):
            self.add_error(
                'latitude',
                'Pilih titik lokasi di peta, lalu pastikan kedua koordinat terisi.',
            )
        if lat is not None and not Decimal('-90') <= lat <= Decimal('90'):
            self.add_error('latitude', 'Latitude harus berada di antara -90 dan 90.')
        if lon is not None and not Decimal('-180') <= lon <= Decimal('180'):
            self.add_error(
                'longitude',
                'Longitude harus berada di antara -180 dan 180.',
            )
        weight = cleaned.get('collected_weight_kg')
        if cleaned.get('cleanup_status') == 'reported' and weight is not None:
            self.add_error(
                'collected_weight_kg',
                'Berat hanya dapat dicatat setelah clean-up dilakukan.',
            )
        return cleaned

    def clean_photo_file(self):
        photo = self.cleaned_data.get('photo_file')
        if photo:
            allowed_types = {'image/jpeg', 'image/png'}
            if photo.content_type not in allowed_types or photo.size > 5 * 1024 * 1024:
                raise forms.ValidationError(
                    'Pilih foto JPG atau PNG dengan ukuran maksimal 5 MB.'
                )
        return photo
