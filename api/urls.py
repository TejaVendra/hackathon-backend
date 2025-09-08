from django.urls import path
from .views import UploadView, GenerateQuizView, ChatView



from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('upload/', UploadView.as_view(), name='upload'),
    path('generate-quiz/', GenerateQuizView.as_view(), name='generate-quiz'),
    path('chat/', ChatView.as_view(), name='chat'),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
