"""Cancel unpaid pending orders whose stock reservation has expired.

Runs the same safe, transactional cancellation path as a failed payment:
reservations are expired/released, the pending payment is cancelled, coupon
usage is restored and the order is marked cancelled with ``payment_status``
``cancelled``. Safe to run repeatedly (e.g. from cron every few minutes).
"""
from django.core.management.base import BaseCommand

from store.services import payments as payments_service


class Command(BaseCommand):
    help = 'Expire overdue stock reservations and cancel unpaid pending orders.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='Report how many orders would be expired without changing anything.',
        )

    def handle(self, *args, **options):
        result = payments_service.expire_stale_payments(dry_run=options['dry_run'])
        prefix = '[dry-run] ' if result['dry_run'] else ''
        self.stdout.write(
            f"{prefix}Checked {result['candidates']} overdue pending order(s); "
            f"expired {result['expired_orders']}."
        )
