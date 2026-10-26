from django import forms

from .models import ActivityLog, Comment


class ActivityLogForm(forms.ModelForm):
    class Meta:
        model = ActivityLog
        fields = [
            'title',
            'location',
            'description',
            'duration_minutes',
            'photo',
            'waste_collected',
            'volunteers_count',
            'distance_covered',
        ]
        labels = {
            'title': 'Judul Kegiatan',
            'location': 'Lokasi',
            'description': 'Deskripsi',
            'duration_minutes': 'Durasi (menit)',
            'photo': 'URL Foto',
            'waste_collected': 'Sampah Terkumpul (kg)',
            'volunteers_count': 'Jumlah Relawan',
            'distance_covered': 'Jangkauan (km)',
        }
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Contoh: Mil pertama yang lebih bersih'}),
            'location': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Contoh: Greenway Trail'}),
            'description': forms.Textarea(attrs={'class': 'form-input', 'rows': 4, 'placeholder': 'Ceritakan aksi clean-up kamu...'}),
            'duration_minutes': forms.NumberInput(attrs={'class': 'form-input', 'min': 1}),
            'photo': forms.URLInput(attrs={'class': 'form-input', 'placeholder': 'https://...'}),
            'waste_collected': forms.NumberInput(attrs={'class': 'form-input', 'step': '0.1', 'min': 0}),
            'volunteers_count': forms.NumberInput(attrs={'class': 'form-input', 'min': 1}),
            'distance_covered': forms.NumberInput(attrs={'class': 'form-input', 'step': '0.1', 'min': 0}),
        }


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
