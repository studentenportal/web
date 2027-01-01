import logging
import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.core.mail import send_mail
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from apps.front.models import InactivityNotice
from apps.events.signals import is_deliverable

logger = logging.getLogger(__name__)
HSR_ADDRESS = re.compile(r"@hsr(\.ch)?$")


def primary_recipient(email):
    """Old @hsr addresses no longer exist; try the matching @ost address."""
    address = (email or "").strip().lower()
    return HSR_ADDRESS.sub(lambda match: "@ost" + (match.group(1) or ""), address)


class Command(BaseCommand):
    help = (
        "Send a confirmation e-mail to users that haven't logged in for a while "
        "(see INACTIVITY_NOTICE_THRESHOLD_DAYS). Users that didn't confirm within "
        "INACTIVITY_CONFIRMATION_PERIOD_DAYS are deleted by `purge_inactive_users`. "
        "Run periodically (e.g. daily via cron)."
    )

    def handle(self, *args, **options):
        User = get_user_model()
        now = timezone.now()
        cutoff = now - timedelta(days=settings.INACTIVITY_NOTICE_THRESHOLD_DAYS)
        users = User.objects.filter(is_active=True).filter(
            Q(last_login__lt=cutoff)
            | (Q(last_login__isnull=True) & Q(date_joined__lt=cutoff))
        )
        sent = 0
        for user in users:
            if user.inactivity_notices.filter(
                Q(confirmed_at__isnull=True) | Q(confirmed_at__gt=cutoff)
            ).exists():
                continue
            original = (user.email or "").strip().lower()
            primary = primary_recipient(original)
            additional = (user.notification_email or "").strip().lower()
            if not primary and not additional:
                continue
            notice = InactivityNotice.objects.create(user=user, token=uuid.uuid4().hex)
            context = {
                "user": user,
                "threshold_days": settings.INACTIVITY_NOTICE_THRESHOLD_DAYS,
                "confirmation_days": settings.INACTIVITY_CONFIRMATION_PERIOD_DAYS,
                "confirm_url": notice.confirmation_url(),
            }
            subject = render_to_string("front/inactivity_notice_subject.txt", context)
            subject = "".join(subject.splitlines())
            body = render_to_string("front/inactivity_notice.txt", context)

            def attempt(recipient):
                reason = "E-Mail not deliverable"
                if is_deliverable(recipient):
                    try:
                        # TODO: concurrent sending + queue (apps/events/signals.py)
                        send_mail(
                            subject,
                            body,
                            settings.DEFAULT_FROM_EMAIL,
                            [recipient],
                        )
                        return True
                    except Exception as exc:
                        reason = exc
                logger.warning(
                    "Could not send inactivity notice to %s for user %s: %s",
                    recipient,
                    user.pk,
                    reason,
                )
                return False

            primary_sent = attempt(primary) if primary else False
            # For an old @hsr address, the rewritten @ost address is tried first and the
            # additional address only if that fails. For an @ost (or other) main address the
            # additional address is still tried when one is configured.
            if (
                additional
                and additional != primary
                and (not HSR_ADDRESS.search(original) or not primary_sent)
            ):
                attempt(additional)
            sent += 1
        self.stdout.write(self.style.SUCCESS("Sent %d inactivity notice(s)." % sent))
