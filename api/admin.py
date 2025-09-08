from django.contrib import admin
from .models import UploadedFile, Quiz, ChatHistory


@admin.register(UploadedFile)
class UploadedFileAdmin(admin.ModelAdmin):
    list_display = ("id", "original_name", "content_type", "created_at")


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    list_display = ("id", "uploaded_file", "created_at")


@admin.register(ChatHistory)
class ChatHistoryAdmin(admin.ModelAdmin):
    list_display = ("id", "uploaded_file", "created_at")

# Register your models here.
