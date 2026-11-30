from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import AvisProduit, NoteVendeur, Question, Reponse, Signalement

for m in (AvisProduit, NoteVendeur, Question, Reponse, Signalement):
    admin.site.register(m, ModelAdmin)
