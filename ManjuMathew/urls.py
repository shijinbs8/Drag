"""
URL configuration for ManjuMathew project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path

from django.conf import settings
from django.conf.urls.static import static
from apps.views import *
urlpatterns = [
    path('admin/', admin.site.urls),
    path('', user_login, name='login'),
    path('index/', index, name='index'),
    path('logout/', user_logout, name='logout'),
    path('upload/', upload_pdf, name='upload_pdf'),
    # path('send/', send_email, name='send_email'),
    path('mail-content/', mail_content, name='mail_content'),
    path('send-email/', send_email1, name='send_email'),
    path('resend-email/<int:mail_id>/', resend_email, name='resend_email'),
    path('sent-mails/', sent_mails, name='sent_mails'),
    path('admin-panel/', secondary_admin, name='secondary_admin'),
    path('admin-panel/login/', secondary_admin_login, name='secondary_admin_login'),
    path('admin-panel/logout/', secondary_admin_logout, name='secondary_admin_logout'),


]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)