from django import forms

from .models import Event, LocationReport


class EventForm(forms.ModelForm):
    class Meta:
        model = Event
        fields = [
            'title',
            'description',
            'location_name',
            'latitude',
            'longitude',
            'event_date',
            'quota',
        ]
        widgets = {
            'event_date': forms.DateTimeInput(attrs={'type': 'datetime-local'}),
            'description': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['description'].required = False
        self.fields['latitude'].required = False
        self.fields['longitude'].required = False


class LocationReportForm(forms.ModelForm):
    class Meta:
        model = LocationReport
        fields = [
            'description',
            'category',
            'urgency',
            'latitude',
            'longitude',
            'photo',
        ]
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['description'].required = False
        self.fields['latitude'].required = False
        self.fields['longitude'].required = False
        self.fields['photo'].required = False
