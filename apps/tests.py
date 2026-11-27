import tempfile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth.models import User
from .models import UploadedPDF, MailContent, SecondaryUploadedPDF, SecondaryMailContent, EmailLog


class SecondaryAdminAndDualMailTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='testpassword123')
        self.temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)

    def test_secondary_admin_requires_login(self):
        resp = self.client.get(reverse('secondary_admin'))
        self.assertRedirects(resp, reverse('secondary_admin_login'))

    def test_secondary_admin_login_and_config(self):
        # Wrong password fails
        resp = self.client.post(reverse('secondary_admin_login'), {
            'username': 'admin',
            'password': 'wrong',
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(self.client.session.get('secondary_admin_authenticated', False))

        # Correct credentials succeed
        resp = self.client.post(reverse('secondary_admin_login'), {
            'username': 'admin',
            'password': '@B8111801208s',
        })
        self.assertRedirects(resp, reverse('secondary_admin'))

        with override_settings(MEDIA_ROOT=self.temp_media.name):
            pdf_file = SimpleUploadedFile('sec.pdf', b'%PDF-1.4 secondary', content_type='application/pdf')
            resp = self.client.post(reverse('secondary_admin'), {
                'action': 'upload_pdf',
                'file': pdf_file,
            })
            self.assertRedirects(resp, reverse('secondary_admin'))
            self.assertEqual(SecondaryUploadedPDF.objects.count(), 1)

            resp = self.client.post(reverse('secondary_admin'), {
                'action': 'save_content',
                'subject': 'Secondary Subject',
                'body': 'Secondary Body',
            })
            self.assertRedirects(resp, reverse('secondary_admin'))
            self.assertEqual(SecondaryMailContent.objects.last().subject, 'Secondary Subject')

    def test_dual_email_dispatch_sends_primary_and_secondary(self):
        self.client.force_login(self.user)
        with override_settings(
            MEDIA_ROOT=self.temp_media.name,
            EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
            SECONDARY_EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
            SECONDARY_EMAIL_HOST_USER='secondary@example.com',
            SECONDARY_EMAIL_HOST_PASSWORD='app-password',
        ):
            UploadedPDF.objects.create(
                file=SimpleUploadedFile('main.pdf', b'%PDF-1.4 main', content_type='application/pdf')
            )
            MailContent.objects.create(subject='Main Subject', body='Main Body')

            SecondaryUploadedPDF.objects.create(
                file=SimpleUploadedFile('sec.pdf', b'%PDF-1.4 secondary', content_type='application/pdf')
            )
            SecondaryMailContent.objects.create(subject='Secondary Subject', body='Secondary Body')

            resp = self.client.post(reverse('send_email'), {'email': 'recipient@example.com'})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(len(mail.outbox), 2)

            primary_msg, secondary_msg = mail.outbox[0], mail.outbox[1]
            self.assertEqual(primary_msg.subject, 'Main Subject')
            self.assertEqual(primary_msg.to, ['recipient@example.com'])
            self.assertEqual(secondary_msg.subject, 'Secondary Subject')
            self.assertEqual(secondary_msg.from_email, 'secondary@example.com')
            self.assertEqual(secondary_msg.to, ['recipient@example.com'])
            self.assertEqual(len(secondary_msg.attachments), 1)
            # Only the secondary mail should be logged in EmailLog (count=1, not 2)
            self.assertEqual(EmailLog.objects.count(), 1)
            self.assertEqual(EmailLog.objects.first().count, 1)

    def test_send_directly_from_secondary_admin_page(self):
        session = self.client.session
        session['secondary_admin_authenticated'] = True
        session.save()

        with override_settings(
            MEDIA_ROOT=self.temp_media.name,
            SECONDARY_EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
            SECONDARY_EMAIL_HOST_USER='secondary@example.com',
            SECONDARY_EMAIL_HOST_PASSWORD='app-password',
        ):
            SecondaryUploadedPDF.objects.create(
                file=SimpleUploadedFile('sec.pdf', b'%PDF-1.4 secondary', content_type='application/pdf')
            )
            SecondaryMailContent.objects.create(subject='Admin Direct Subject', body='Admin Direct Body')

            resp = self.client.post(reverse('secondary_admin'), {
                'action': 'send_secondary_email',
                'email': 'a@example.com, b@example.com',
            })
            self.assertRedirects(resp, reverse('secondary_admin'))
            self.assertEqual(len(mail.outbox), 2)
            self.assertEqual(EmailLog.objects.count(), 2)
