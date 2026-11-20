from django.db import models


class Location(models.Model):
    name = models.CharField(max_length=200, verbose_name="Nama Lokasi")
    description = models.TextField(blank=True, verbose_name="Deskripsi")
    latitude = models.FloatField(verbose_name="Latitude")
    longitude = models.FloatField(verbose_name="Longitude")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Dibuat Pada")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return str(self.name)
