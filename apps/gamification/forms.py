from decimal import Decimal

from django import forms

MAX_REPORT_KG = Decimal("5000")


class ReportReviewForm(forms.Form):
    """Admin decision on a cleaned report; the weight is confirmed (or corrected) on verify."""

    collected_weight_kg = forms.DecimalField(
        label="Berat sampah (kg)",
        required=False,
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        max_value=MAX_REPORT_KG,
        error_messages={
            "invalid": "Berat harus berupa angka.",
            "min_value": "Berat minimal 0.01 kg.",
            "max_value": f"Berat maksimal {MAX_REPORT_KG} kg per laporan.",
            "max_decimal_places": "Berat maksimal 2 angka di belakang koma.",
            "max_digits": "Angka berat terlalu panjang.",
        },
    )

    def __init__(self, *args, decision, report, **kwargs):
        super().__init__(*args, **kwargs)
        self.decision = decision
        self.report = report

    def clean(self):
        cleaned = super().clean()
        if self.decision == "verify" and not self.errors:
            weight = cleaned.get("collected_weight_kg") or self.report.collected_weight_kg
            if not weight:
                raise forms.ValidationError(
                    f"LP-{self.report.pk} belum punya berat sampah, isi beratnya dulu sebelum verifikasi."
                )
            cleaned["collected_weight_kg"] = weight
        return cleaned


class ContentDeleteForm(forms.Form):
    reason = forms.ChoiceField(
        label="Alasan",
        error_messages={
            "required": "Pilih alasan penghapusan.",
            "invalid_choice": "Pilih alasan penghapusan yang tersedia.",
        },
    )

    def __init__(self, *args, reasons, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reason"].choices = list(reasons.items())


class EventInviteForm(forms.Form):
    friends = forms.TypedMultipleChoiceField(
        label="Teman",
        coerce=int,
        error_messages={
            "required": "Pilih minimal satu teman.",
            "invalid_choice": "Ada teman yang tidak bisa diajak ke event ini.",
        },
    )

    def __init__(self, *args, candidates, invited, limit, **kwargs):
        super().__init__(*args, **kwargs)
        self.invited = invited
        self.limit = limit
        self.fields["friends"].choices = [(pk, pk) for pk in candidates]

    def clean_friends(self):
        chosen = [pk for pk in self.cleaned_data["friends"] if pk not in self.invited]
        if not chosen:
            raise forms.ValidationError("Teman yang dipilih sudah pernah diajak.")
        if len(chosen) > self.limit:
            raise forms.ValidationError(f"Maksimal {self.limit} teman sekali kirim.")
        return chosen
