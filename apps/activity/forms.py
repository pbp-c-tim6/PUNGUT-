from django import forms

from .models import ActivityLog, Comment


class ActivityLogForm(forms.ModelForm):
    class Meta:
        model = ActivityLog
        fields = [
            'title', 'location', 'description', 'duration_minutes', 'photo_file',
            'waste_collected', 'volunteers_count','distance_covered', 'waste_category'
        ]
        labels = {
            'title': 'Judul Kegiatan', 'location': 'Lokasi', 'description': 'Deskripsi',
            'duration_minutes': 'Durasi (menit)', 'photo_file': 'Foto Kegiatan',
            'waste_collected': 'Sampah Terkumpul (kg)', 'volunteers_count': 'Jumlah Relawan',
            'distance_covered': 'Jangkauan (km)', 'waste_category': 'kategory sampah dominan',
        }
        widgets = {
            'title': forms.TextInput(
                attrs={
                    'class': 'form-input',
                    'placeholder': 'Contoh: Mil pertama yang lebih bersih',
                }
            ),
            'location': forms.TextInput(
                attrs={
                    'class': 'form-input',
                    'placeholder': 'Contoh: Greenway Trail',
                }
            ),
            'description': forms.Textarea(
                attrs={
                    'class': 'form-input',
                    'rows': 4,
                    'placeholder': 'Ceritakan aksi clean-up kamu...',
                }
            ),
            'duration_minutes': forms.NumberInput(
                attrs={'class': 'form-input', 'min': 1}
            ),
            'photo_file': forms.FileInput(
                attrs={
                    'accept': 'image/jpeg,image/png',
                    'class': 'activity-file-input',
                    'aria-describedby': 'photo-upload-help photo-upload-error',
                }
            ),
            'waste_collected': forms.NumberInput(
                attrs={'class': 'form-input', 'step': '0.1', 'min': 0}
            ),
            'volunteers_count': forms.NumberInput(
                attrs={'class': 'form-input', 'min': 1}
            ),
            'distance_covered': forms.NumberInput(
                attrs={'class': 'form-input', 'step': '0.1', 'min': 0}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in (
            'waste_collected',
            'volunteers_count',
            'distance_covered',
            'waste_category',
        ):
            self.fields[field_name].required = False

    def clean(self):
        cleaned = super().clean()
        defaults = {
            'waste_collected': 0.0,
            'volunteers_count': 1,
            'distance_covered': 0.0,
            'waste_category': 'mixed',
        }
        for field_name, default_value in defaults.items():
            if cleaned.get(field_name) is None:
                cleaned[field_name] = default_value
        return cleaned


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ['content']
        widgets = {
            'content': forms.Textarea(
                attrs={
                    'rows': 3,
                    'placeholder': 'Tulis komentar yang membangun...',
                }
            ),
        }
        labels = {'content': 'Komentar'}
