import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from consultations.models import ConsultationSession, SessionStatus
from consultations.services import SessionNotActive, bill_session

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Bill every consultation session that is in progress."

    def add_arguments(self, parser):
        parser.add_argument(
            "--interval",
            type=int,
            default=0,
            help="Keep running and bill again every N seconds.",
        )

    def handle(self, *args, interval: int, **options):
        self.bill_once()
        while interval > 0:
            time.sleep(interval)
            close_old_connections()
            self.bill_once()

    def bill_once(self) -> None:
        processed = ended = failed = 0
        for session in ConsultationSession.objects.filter(status=SessionStatus.IN_PROGRESS):
            try:
                session = bill_session(session)
            except SessionNotActive:
                continue
            except Exception:
                failed += 1
                logger.exception("Billing failed for session %s.", session.pk)
                continue
            processed += 1
            if session.status == SessionStatus.COMPLETED:
                ended += 1
        self.stdout.write(
            f"Processed {processed} session(s): {ended} ended for insufficient balance, "
            f"{failed} failed."
        )
        self.stdout.flush()
