"""Real database aggregates for CRM dashboard, analytics and finance.

Definitions used consistently:
- Billable order = any order whose status is not ``cancelled`` or ``refunded``.
- Gross sales = sum of ``Order.total`` over billable orders.
- Net profit = (sum of items subtotal - order discounts) - COGS (sum of
  ``OrderItem.unit_cost * quantity`` snapshots). Tax is a pass-through and
  delivery fee is excluded (shipping cost is not tracked).
"""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Sum, Value
from django.db.models.functions import Coalesce, TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from ..models import Expense, Order, OrderItem, Payment, Product, Refund, ReturnRequest, User
from ..permissions import Role
from .pricing import money

BILLABLE_EXCLUDE = [Order.Status.CANCELLED, Order.Status.REFUNDED]
MONEY_FIELD = DecimalField(max_digits=16, decimal_places=2)
ZERO = Value(Decimal('0.00'), output_field=MONEY_FIELD)


def _sum(expr):
    return Coalesce(Sum(expr), ZERO)


def billable_orders():
    return Order.objects.exclude(status__in=BILLABLE_EXCLUDE)


def _month_key(year, month, delta=0):
    total = year * 12 + (month - 1) + delta
    return total // 12, total % 12 + 1


def _local_month_key(dt):
    return timezone.localtime(dt).strftime('%Y-%m')


def _parse_date(value, field_name='date'):
    from .errors import ServiceError
    try:
        return datetime.strptime(str(value), '%Y-%m-%d').date()
    except (TypeError, ValueError):
        raise ServiceError('INVALID_DATE', f'Invalid {field_name}; expected YYYY-MM-DD.')


def _range_bounds(from_date=None, to_date=None):
    """Return (start, end) aware datetimes for an inclusive date range."""
    today = timezone.localdate()
    to_date = to_date or today
    from_date = from_date or (to_date - timedelta(days=29))
    if from_date > to_date:
        from .errors import ServiceError
        raise ServiceError('INVALID_DATE_RANGE', '"from" date must be on or before "to" date.')
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(from_date, time.min), tz)
    end = timezone.make_aware(datetime.combine(to_date + timedelta(days=1), time.min), tz)
    return start, end


def _low_stock_queryset():
    return Product.objects.filter(
        is_active=True, stock_quantity__gt=0, stock_quantity__lte=F('low_stock_threshold'),
    )


def _out_of_stock_queryset():
    return Product.objects.filter(is_active=True, stock_quantity=0)


def best_sellers(limit=5, orders=None, from_date=None, to_date=None):
    orders = orders if orders is not None else billable_orders()
    items = OrderItem.objects.filter(order__in=orders)
    if from_date or to_date:
        start, end = _range_bounds(from_date, to_date)
        items = items.filter(order__created_at__gte=start, order__created_at__lt=end)
    rows = (
        items.values('product_id', 'product_name', 'product_sku')
        .annotate(units_sold=Sum('quantity'), revenue=_sum('line_total'))
        .order_by('-units_sold', '-revenue')[:limit]
    )
    return [
        {
            'product_id': row['product_id'],
            'name': row['product_name'],
            'sku': row['product_sku'],
            'units_sold': row['units_sold'],
            'revenue': str(money(row['revenue'])),
        }
        for row in rows
    ]


def sales_series(from_date=None, to_date=None, interval='daily'):
    from .errors import ServiceError
    if isinstance(from_date, str):
        from_date = _parse_date(from_date, 'from')
    if isinstance(to_date, str):
        to_date = _parse_date(to_date, 'to')
    start, end = _range_bounds(from_date, to_date)
    interval = (interval or 'daily').lower()
    trunc_map = {'daily': TruncDate, 'weekly': TruncWeek, 'monthly': TruncMonth}
    if interval not in trunc_map:
        raise ServiceError('INVALID_INTERVAL', 'Interval must be daily, weekly or monthly.')
    rows = (
        billable_orders()
        .filter(created_at__gte=start, created_at__lt=end)
        .annotate(period=trunc_map[interval]('created_at'))
        .values('period')
        .annotate(revenue=_sum('total'), orders=Count('id'))
        .order_by('period')
    )
    result = []
    for row in rows:
        period = row['period']
        if interval == 'monthly':
            label = period.strftime('%Y-%m')
        else:
            label = period.isoformat() if hasattr(period, 'isoformat') else str(period)
        result.append({'date': label, 'revenue': str(money(row['revenue'])), 'orders': row['orders']})
    return result


def top_products(limit=5, from_date=None, to_date=None):
    if isinstance(from_date, str):
        from_date = _parse_date(from_date, 'from')
    if isinstance(to_date, str):
        to_date = _parse_date(to_date, 'to')
    return best_sellers(limit=limit, from_date=from_date, to_date=to_date)


def inventory_health():
    products = Product.objects.filter(is_active=True)
    total_skus = products.count()
    out_of_stock = products.filter(stock_quantity=0).count()
    low_stock = products.filter(stock_quantity__gt=0, stock_quantity__lte=F('low_stock_threshold')).count()
    in_stock = total_skus - out_of_stock - low_stock

    cost_value = ExpressionWrapper(F('stock_quantity') * F('cost_price'), output_field=MONEY_FIELD)
    valuation = products.aggregate(
        stock_value=Coalesce(Sum(cost_value), ZERO),
        retail_value=Coalesce(
            Sum(ExpressionWrapper(F('stock_quantity') * F('price'), output_field=MONEY_FIELD)), ZERO,
        ),
    )

    cutoff = timezone.now() - timedelta(days=30)
    recent_sold_ids = set(
        OrderItem.objects.filter(order__created_at__gte=cutoff)
        .exclude(order__status__in=BILLABLE_EXCLUDE)
        .exclude(product_id__isnull=True)
        .values_list('product_id', flat=True).distinct()
    )
    slow_qs = (
        products.filter(stock_quantity__gt=0).exclude(id__in=recent_sold_ids)
        .annotate(last_sale=Max('order_items__order__created_at'))
        .order_by('-stock_quantity')[:10]
    )
    now = timezone.now()
    slow_movers = []
    for product in slow_qs:
        slow_movers.append({
            'product_id': product.id,
            'name': product.name,
            'sku': product.sku,
            'quantity': product.stock_quantity,
            'last_sold_at': product.last_sale,
            'days_without_sale': (now - product.last_sale).days if product.last_sale else None,
            'never_sold': product.last_sale is None,
        })

    return {
        'total_skus': total_skus,
        'in_stock': in_stock,
        'low_stock': low_stock,
        'out_of_stock': out_of_stock,
        'stock_value': str(money(valuation['stock_value'])),
        'retail_value': str(money(valuation['retail_value'])),
        'slow_movers': slow_movers[:5],
    }


def dashboard_summary():
    orders = billable_orders()
    totals = orders.aggregate(
        gross_sales=_sum('total'),
        item_subtotal=_sum('subtotal'),
        discounts=_sum('discount_amount'),
        order_count=Count('id'),
    )
    cogs = OrderItem.objects.filter(order__in=orders).aggregate(
        value=_sum(ExpressionWrapper(F('unit_cost') * F('quantity'), output_field=MONEY_FIELD)),
    )['value']
    gross_sales = money(totals['gross_sales'])
    order_count = totals['order_count'] or 0
    net_profit = money((totals['item_subtotal'] or Decimal('0')) - (totals['discounts'] or Decimal('0')) - (cogs or Decimal('0')))
    aov = money(gross_sales / order_count) if order_count else Decimal('0.00')

    now = timezone.now()
    customers = User.objects.filter(role=Role.CUSTOMER)
    low_stock_qs = _low_stock_queryset().order_by('stock_quantity', 'name')
    out_qs = _out_of_stock_queryset().order_by('name')

    # Last 6 months revenue trend (includes empty months as zero).
    current = timezone.localtime(now)
    months = [_month_key(current.year, current.month, delta) for delta in range(-5, 1)]
    start_year, start_month = months[0]
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime(start_year, start_month, 1), tz)
    month_rows = (
        orders.filter(created_at__gte=start_dt)
        .annotate(period=TruncMonth('created_at'))
        .values('period')
        .annotate(revenue=_sum('total'), orders=Count('id'))
    )
    buckets = {f'{y:04d}-{m:02d}': {'period': f'{y:04d}-{m:02d}', 'revenue': Decimal('0.00'), 'orders': 0} for y, m in months}
    for row in month_rows:
        key = _local_month_key(row['period'])
        if key in buckets:
            buckets[key]['revenue'] = money(row['revenue'])
            buckets[key]['orders'] = row['orders']
    sales_trend = [
        {'period': b['period'], 'revenue': str(b['revenue']), 'orders': b['orders']}
        for b in buckets.values()
    ]

    recent = [
        {
            'id': order.id,
            'order_number': order.order_number,
            'customer_name': order.user.get_full_name().strip() or order.user.username,
            'customer_email': order.user.email,
            'status': order.status,
            'payment_status': order.payment_status,
            'total': str(money(order.total)),
            'created_at': order.created_at,
        }
        for order in Order.objects.select_related('user').order_by('-created_at')[:5]
    ]

    alerts = []
    pending_orders = Order.objects.filter(status=Order.Status.PENDING).count()
    if pending_orders:
        alerts.append({'type': 'pending_orders', 'message': f'{pending_orders} order(s) awaiting confirmation.'})
    for product in low_stock_qs[:5]:
        alerts.append({
            'type': 'low_stock',
            'message': f'{product.name} is low on stock ({product.stock_quantity} left).',
            'product_id': product.id,
        })
    for product in out_qs[:5]:
        alerts.append({
            'type': 'out_of_stock',
            'message': f'{product.name} is out of stock.',
            'product_id': product.id,
        })
    pending_returns = ReturnRequest.objects.filter(status=ReturnRequest.Status.REQUESTED).count()
    if pending_returns:
        alerts.append({'type': 'pending_returns', 'message': f'{pending_returns} return request(s) pending review.'})

    return {
        'summary': {
            'total_sales': str(gross_sales),
            'total_revenue': str(gross_sales),
            'net_profit': str(net_profit),
            'order_count': order_count,
            'pending_orders': pending_orders,
            'completed_orders': Order.objects.filter(status=Order.Status.DELIVERED).count(),
            'total_orders': Order.objects.count(),
            'cancelled_orders': Order.objects.filter(status=Order.Status.CANCELLED).count(),
            'average_order_value': str(aov),
            'total_customers': customers.count(),
            'new_customers_30d': customers.filter(date_joined__gte=now - timedelta(days=30)).count(),
            'low_stock_count': low_stock_qs.count(),
            'out_of_stock_count': out_qs.count(),
        },
        'sales_trend': sales_trend,
        'best_sellers': best_sellers(limit=5, orders=orders),
        'recent_orders': recent,
        'alerts': alerts,
        'low_stock': [
            {
                'product_id': p.id, 'name': p.name, 'sku': p.sku,
                'stock_quantity': p.stock_quantity, 'low_stock_threshold': p.low_stock_threshold,
            }
            for p in low_stock_qs[:5]
        ],
    }


def finance_summary():
    payments = Payment.objects.all()
    by_status = {}
    for row in payments.values('status').annotate(count=Count('id'), total=Sum('amount')):
        by_status[row['status']] = {'count': row['count'], 'total': str(money(row['total']))}

    by_method = [
        {
            'method': row['method'], 'status': row['status'],
            'count': row['count'], 'total': str(money(row['total'])),
        }
        for row in payments.values('method', 'status').annotate(count=Count('id'), total=Sum('amount'))
        .order_by('method', 'status')
    ]

    def total_for(*statuses):
        return payments.filter(status__in=statuses).aggregate(value=Coalesce(Sum('amount'), ZERO))['value']

    # Money actually collected includes fully refunded payments: the cash was
    # received first and is then deducted again through refunds_total.
    collected = money(total_for(Payment.Status.SUCCESS, Payment.Status.REFUNDED))
    pending = money(total_for(Payment.Status.PENDING, Payment.Status.INITIATED))
    failed = money(total_for(Payment.Status.FAILED, Payment.Status.CANCELLED))
    refunds_total = money(
        Refund.objects.filter(status=Refund.Status.SUCCESS).aggregate(value=Coalesce(Sum('amount'), ZERO))['value'],
    )
    refunds_pending = money(
        Refund.objects.filter(status=Refund.Status.PENDING).aggregate(value=Coalesce(Sum('amount'), ZERO))['value'],
    )
    expenses_total = money(Expense.objects.aggregate(value=Coalesce(Sum('amount'), ZERO))['value'])
    cod_pending = payments.filter(method=Payment.Method.COD, status=Payment.Status.PENDING)
    cod_agg = cod_pending.aggregate(value=Coalesce(Sum('amount'), ZERO), count=Count('id'))

    return {
        'collected': str(collected),
        'pending': str(pending),
        'failed_or_cancelled': str(failed),
        'refunds_total': str(refunds_total),
        'refunds_pending': str(refunds_pending),
        'expenses_total': str(expenses_total),
        'net_cash': str(money(collected - refunds_total - expenses_total)),
        'cod_pending_count': cod_agg['count'],
        'cod_pending_amount': str(money(cod_agg['value'])),
        'by_status': by_status,
        'by_method': by_method,
        'transactions_count': payments.count(),
    }
