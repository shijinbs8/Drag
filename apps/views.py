import json
import re
from datetime import timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.mail import EmailMessage, get_connection
from django.contrib import messages
from django.utils import timezone
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from .models import UploadedPDF, MailContent, EmailLog, SecondaryUploadedPDF, SecondaryMailContent


def record_email_log(recipient, status, user):
    """
    Update an existing EmailLog for recipient (incrementing count & timestamp),
    or create a new EmailLog if this recipient hasn't been logged yet.
    """
    log = EmailLog.objects.filter(recipient=recipient).first()
    if log:
        log.count += 1
        log.status = status
        log.user = user
        log.sent_at = timezone.now()
        log.save()
    else:
        log = EmailLog.objects.create(
            recipient=recipient,
            status=status,
            user=user,
            count=1
        )
    return log


def get_chart_data():
    today = timezone.now().date()

    # 1. Top 5 Frequently Sent Emails (ordered by count)
    top_5_query = EmailLog.objects.filter(status='Success').order_by('-count')[:5]

    top_5_labels = [log.recipient for log in top_5_query]
    top_5_data = [log.count for log in top_5_query]

    # 2. Activity Trend over last 7 days
    last_7_days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    day_labels = [d.strftime('%b %d') for d in last_7_days]

    daily_success_map = {d: 0 for d in last_7_days}
    daily_failed_map = {d: 0 for d in last_7_days}

    daily_logs = EmailLog.objects.filter(sent_at__date__gte=today - timedelta(days=6))\
        .annotate(date=TruncDate('sent_at'))\
        .values('date', 'status')\
        .annotate(total=Sum('count'))

    for log in daily_logs:
        log_date = log['date']
        if log_date in daily_success_map:
            if log['status'] == 'Success':
                daily_success_map[log_date] = log['total'] or 0
            else:
                daily_failed_map[log_date] = log['total'] or 0

    daily_success_data = [daily_success_map[d] for d in last_7_days]
    daily_failed_data = [daily_failed_map[d] for d in last_7_days]

    return {
        'top_5_labels_json': json.dumps(top_5_labels),
        'top_5_data_json': json.dumps(top_5_data),
        'day_labels_json': json.dumps(day_labels),
        'daily_success_json': json.dumps(daily_success_data),
        'daily_failed_json': json.dumps(daily_failed_data),
        'top_5_list': [{'recipient': l.recipient, 'total': l.count} for l in top_5_query],
    }


@login_required
def index(request):
    today = timezone.now().date()
    yesterday = today - timedelta(days=1)

    today_sent = EmailLog.objects.filter(status='Success', sent_at__date=today).aggregate(t=Sum('count'))['t'] or 0
    yesterday_sent = EmailLog.objects.filter(status='Success', sent_at__date=yesterday).aggregate(t=Sum('count'))['t'] or 0

    if request.method == 'POST' and 'file' in request.FILES:
        UploadedPDF.objects.all().delete()
        UploadedPDF.objects.create(file=request.FILES['file'])
        messages.success(request, 'PDF uploaded successfully!')
        return redirect('index')

    pdf = UploadedPDF.objects.last()
    total_sent = EmailLog.objects.filter(status='Success').aggregate(t=Sum('count'))['t'] or 0
    failed_sent = EmailLog.objects.filter(status='Failed').aggregate(t=Sum('count'))['t'] or 0

    chart_data = get_chart_data()

    context = {
        'pdf': pdf,
        'total_sent': total_sent,
        'today_sent': today_sent,
        'yesterday_sent': yesterday_sent,
        'failed_sent': failed_sent,
        **chart_data
    }

    return render(request, 'index.html', context)


@login_required
def mail_content(request):
    mail = MailContent.objects.last()
    if request.method == 'POST':
        subject = request.POST.get('subject')
        body = request.POST.get('body')
        MailContent.objects.all().delete()
        MailContent.objects.create(subject=subject, body=body)
        messages.success(request, "Mail content updated successfully!")
        return redirect('mail_content')

    return render(request, 'mail_content.html', {'mail': mail})


def parse_recipient_emails(recipient_raw):
    """Split comma/whitespace/newline-separated email input into valid addresses."""
    raw_list = re.split(r'[\s,;\n]+', recipient_raw or '')
    return [e.strip() for e in raw_list if e.strip() and '@' in e]


def send_secondary_email(recipient):
    """
    Send the secondary email using SECONDARY_EMAIL_* settings and the
    PDF/content configured in the secondary Admin panel.
    Returns (True, None) on success, (False, error_msg) on failure,
    or (None, skip_reason) if secondary mail is not yet configured.
    """
    sec_user = getattr(settings, 'SECONDARY_EMAIL_HOST_USER', '')
    sec_password = getattr(settings, 'SECONDARY_EMAIL_HOST_PASSWORD', '')
    if not sec_user or not sec_password:
        return None, "Secondary email credentials are not configured in settings.py."

    sec_pdf = SecondaryUploadedPDF.objects.last()
    sec_mail = SecondaryMailContent.objects.last()
    if not sec_pdf or not sec_mail:
        return None, "Secondary PDF or mail content is not set in the Admin panel."

    try:
        connection = get_connection(
            backend=getattr(settings, 'SECONDARY_EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend'),
            host=getattr(settings, 'SECONDARY_EMAIL_HOST', 'smtp.gmail.com'),
            port=getattr(settings, 'SECONDARY_EMAIL_PORT', 587),
            username=sec_user,
            password=sec_password,
            use_tls=getattr(settings, 'SECONDARY_EMAIL_USE_TLS', True),
        )
        sec_email = EmailMessage(
            subject=sec_mail.subject,
            body=sec_mail.body,
            from_email=sec_user,
            to=[recipient],
            connection=connection,
        )
        sec_email.attach_file(sec_pdf.file.path)
        sec_email.send()
        return True, None
    except Exception as e:
        return False, str(e)


@login_required
def send_email1(request):
    pdf = UploadedPDF.objects.last()
    mail_content = MailContent.objects.last()

    if not pdf or not mail_content:
        messages.error(request, "Please upload a PDF and set mail content first.")
        return redirect('index')

    if request.method == 'POST':
        recipient_list = parse_recipient_emails(request.POST.get('email', ''))

        if not recipient_list:
            messages.error(request, "Please provide a valid recipient email address.")
        else:
            success_count = 0
            fail_count = 0

            for recipient in recipient_list:
                try:
                    email = EmailMessage(
                        subject=mail_content.subject,
                        body=mail_content.body,
                        from_email='youremail@gmail.com',
                        to=[recipient],
                    )
                    email.attach_file(pdf.file.path)
                    email.send()

                    success_count += 1
                    messages.success(request, f"Email sent successfully to {recipient}.")

                    sec_ok, _ = send_secondary_email(recipient)
                    if sec_ok is True:
                        record_email_log(recipient=recipient, status='Success', user=request.user)
                    elif sec_ok is False:
                        record_email_log(recipient=recipient, status='Failed', user=request.user)
                except Exception as e:
                    fail_count += 1
                    messages.error(request, f"Failed to send email to {recipient}: {e}")

            if len(recipient_list) > 1 and success_count > 0:
                messages.info(request, f"Batch send summary: {success_count} succeeded, {fail_count} failed.")

    total_sent = EmailLog.objects.filter(status='Success').aggregate(t=Sum('count'))['t'] or 0
    return render(request, 'send_email.html', {
        'pdf': pdf,
        'mail_content': mail_content,
        'total_sent': total_sent,
        'secondary_pdf': SecondaryUploadedPDF.objects.last(),
        'secondary_mail': SecondaryMailContent.objects.last(),
        'secondary_email_user': getattr(settings, 'SECONDARY_EMAIL_HOST_USER', ''),
    })


@login_required
def resend_email(request, mail_id):
    mail_log = get_object_or_404(EmailLog, id=mail_id)
    recipient = mail_log.recipient
    pdf = UploadedPDF.objects.last()
    mail_content = MailContent.objects.last()

    if not pdf or not mail_content:
        messages.error(request, "Please upload a PDF and set mail content first.")
        return redirect('send_email')

    try:
        email = EmailMessage(
            subject=mail_content.subject,
            body=mail_content.body,
            from_email='youremail@gmail.com',
            to=[recipient],
        )
        email.attach_file(pdf.file.path)
        email.send()

        messages.success(request, f"Resent email successfully to {recipient}.")

        sec_ok, _ = send_secondary_email(recipient)
        if sec_ok is True:
            record_email_log(recipient=recipient, status='Success', user=request.user)
        elif sec_ok is False:
            record_email_log(recipient=recipient, status='Failed', user=request.user)
    except Exception as e:
        messages.error(request, f"Failed to resend email to {recipient}: {e}")

    return redirect('sent_mails')


# ---------- LOGIN ----------
def user_login(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            return redirect('index')
        else:
            messages.error(request, 'Invalid username or password')
    return render(request, 'login.html')


# ---------- LOGOUT ----------
def user_logout(request):
    logout(request)
    return redirect('login')


# ---------- UPLOAD PDF ----------
@login_required
def upload_pdf(request):
    if request.method == 'POST':
        if 'file' in request.FILES:
            UploadedPDF.objects.all().delete()
            UploadedPDF.objects.create(file=request.FILES['file'])
            messages.success(request, 'PDF uploaded successfully!')
            return redirect('send_email')

    pdf = UploadedPDF.objects.last()
    total_sent = EmailLog.objects.filter(status='Success').aggregate(t=Sum('count'))['t'] or 0
    return render(request, 'upload_pdf.html', {'pdf': pdf, 'total_sent': total_sent})


@login_required
def sent_mails(request):
    mails = EmailLog.objects.all().order_by('-sent_at')
    chart_data = get_chart_data()

    context = {
        'mails': mails,
        **chart_data
    }

    return render(request, 'sent_mails.html', context)


# ---------- SECONDARY ADMIN PANEL ----------
def secondary_admin_login(request):
    if request.session.get('secondary_admin_authenticated'):
        return redirect('secondary_admin')

    if request.method == 'POST':
        username = request.POST.get('username', '')
        password = request.POST.get('password', '')
        expected_user = getattr(settings, 'SECONDARY_ADMIN_USERNAME', 'admin')
        expected_pass = getattr(settings, 'SECONDARY_ADMIN_PASSWORD', '@B8111801208s')

        if username == expected_user and password == expected_pass:
            request.session['secondary_admin_authenticated'] = True
            messages.success(request, 'Welcome to the Secondary Admin Panel.')
            return redirect('secondary_admin')
        else:
            messages.error(request, 'Invalid admin username or password.')

    return render(request, 'secondary_admin_login.html')


def secondary_admin_logout(request):
    request.session.pop('secondary_admin_authenticated', None)
    messages.info(request, 'Secondary Admin Panel locked.')
    return redirect('secondary_admin_login')


def secondary_admin(request):
    if not request.session.get('secondary_admin_authenticated'):
        return redirect('secondary_admin_login')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'upload_pdf' and 'file' in request.FILES:
            SecondaryUploadedPDF.objects.all().delete()
            SecondaryUploadedPDF.objects.create(file=request.FILES['file'])
            messages.success(request, 'Secondary PDF uploaded successfully!')
            return redirect('secondary_admin')
        elif action == 'save_content':
            subject = request.POST.get('subject', '').strip()
            body = request.POST.get('body', '').strip()
            if subject and body:
                SecondaryMailContent.objects.all().delete()
                SecondaryMailContent.objects.create(subject=subject, body=body)
                messages.success(request, 'Secondary mail content updated successfully!')
            else:
                messages.error(request, 'Both subject and body are required.')
            return redirect('secondary_admin')
        elif action == 'send_secondary_email':
            recipient_list = parse_recipient_emails(request.POST.get('email', ''))
            if not recipient_list:
                messages.error(request, 'Please provide at least one valid recipient email address.')
                return redirect('secondary_admin')

            log_user = request.user if request.user.is_authenticated else None
            success_count = 0
            fail_count = 0

            for recipient in recipient_list:
                sec_ok, sec_msg = send_secondary_email(recipient)
                if sec_ok is True:
                    log = record_email_log(recipient=recipient, status='Success', user=log_user)
                    success_count += 1
                    messages.success(
                        request,
                        f"Secondary email sent to {recipient} (Total: {log.count}x)"
                    )
                elif sec_ok is False:
                    record_email_log(recipient=recipient, status='Failed', user=log_user)
                    fail_count += 1
                    messages.error(request, f"Failed to send secondary email to {recipient}: {sec_msg}")
                else:
                    messages.error(request, sec_msg)
                    break

            if len(recipient_list) > 1 and (success_count > 0 or fail_count > 0):
                messages.info(request, f"Secondary batch summary: {success_count} succeeded, {fail_count} failed.")
            return redirect('secondary_admin')

    context = {
        'secondary_pdf': SecondaryUploadedPDF.objects.last(),
        'secondary_mail': SecondaryMailContent.objects.last(),
        'secondary_email_user': getattr(settings, 'SECONDARY_EMAIL_HOST_USER', ''),
        'total_sent': EmailLog.objects.filter(status='Success').aggregate(t=Sum('count'))['t'] or 0,
    }
    return render(request, 'secondary_admin.html', context)