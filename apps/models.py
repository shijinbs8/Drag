from django.db import models

# Create your models here.
from django.db import models
from django.contrib.auth.models import User

class UploadedPDF(models.Model):
    file = models.FileField(upload_to='pdfs/')
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.file.name
    
class MailContent(models.Model):
    subject = models.CharField(max_length=255)
    body = models.TextField()

    def __str__(self):
        return self.subject


class EmailLog(models.Model):
    recipient = models.EmailField()
    count = models.PositiveIntegerField(default=1)
    sent_at = models.DateTimeField(auto_now=True)
    status = models.CharField(max_length=10, choices=[('Success', 'Success'), ('Failed', 'Failed')])
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)

    def __str__(self):
        return f"{self.recipient} - {self.status} (Sent {self.count} times)"

    @property
    def is_sent_today(self):
        if not self.sent_at:
            return False
        from django.utils import timezone
        return self.sent_at.date() == timezone.now().date()


class SecondaryUploadedPDF(models.Model):
    file = models.FileField(upload_to='secondary_pdfs/')
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.file.name


class SecondaryMailContent(models.Model):
    subject = models.CharField(max_length=255)
    body = models.TextField()

    def __str__(self):
        return self.subject


