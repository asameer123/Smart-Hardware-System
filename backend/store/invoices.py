"""Printable HTML invoice renderer (shared by customer and CRM endpoints)."""
from decimal import Decimal

from django.utils.html import escape

from .models import StorefrontSettings


def _money(value):
    return f'{Decimal(value or 0):,.2f}'


def render_invoice_html(order):
    settings_obj = StorefrontSettings.load()
    rows = []
    for item in order.items.all():
        rows.append(
            '<tr>'
            f'<td>{escape(item.product_name)}</td>'
            f'<td>{escape(item.product_sku)}</td>'
            f'<td class="num">{item.quantity}</td>'
            f'<td class="num">{_money(item.unit_price)}</td>'
            f'<td class="num">{_money(item.line_total)}</td>'
            '</tr>'
        )
    items_html = '\n'.join(rows) or '<tr><td colspan="5">No items</td></tr>'

    payment = getattr(order, 'payment', None) if hasattr(order, 'payment') else None
    payment_method = payment.method if payment else order.payment_method
    payment_status = payment.status if payment else order.payment_status

    business_name = escape(settings_obj.business_name or 'Smart Hardware')
    contact_bits = ' · '.join(
        bit for bit in (
            escape(settings_obj.contact_phone or ''),
            escape(settings_obj.contact_email or ''),
        ) if bit
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Invoice {escape(order.order_number)}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: #1B1C1A; margin: 32px; }}
  h1 {{ margin: 0 0 4px; font-size: 22px; }}
  .muted {{ color: #5B6470; font-size: 13px; }}
  .header {{ display: flex; justify-content: space-between; border-bottom: 2px solid #F26A1B; padding-bottom: 16px; margin-bottom: 20px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 16px; font-size: 14px; }}
  th, td {{ text-align: left; padding: 8px 6px; border-bottom: 1px solid #E4E7EB; }}
  th {{ background: #F7F8FA; font-size: 12px; text-transform: uppercase; letter-spacing: .04em; }}
  .num {{ text-align: right; }}
  .totals {{ margin-top: 16px; margin-left: auto; width: 280px; font-size: 14px; }}
  .totals td {{ border: none; padding: 4px 6px; }}
  .totals .grand td {{ font-weight: 700; font-size: 16px; border-top: 1px solid #1B1C1A; padding-top: 8px; }}
  .meta {{ margin-top: 20px; font-size: 13px; line-height: 1.6; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <h1>{business_name}</h1>
      <div class="muted">{contact_bits}</div>
      <div class="muted">{escape(settings_obj.address or '')}</div>
    </div>
    <div style="text-align:right">
      <h1>Invoice</h1>
      <div class="muted">Order {escape(order.order_number)}</div>
      <div class="muted">{escape(order.created_at.strftime('%Y-%m-%d %H:%M'))}</div>
    </div>
  </div>

  <div class="meta">
    <strong>Customer:</strong> {escape(order.user.get_full_name().strip() or order.user.username)} ({escape(order.user.email)})<br>
    <strong>Ship to:</strong> {escape(order.shipping_name)}, {escape(order.shipping_address)}, {escape(order.shipping_city)}<br>
    <strong>Phone:</strong> {escape(order.shipping_phone)}<br>
    <strong>Status:</strong> {escape(str(order.status))} · <strong>Payment:</strong> {escape(str(payment_method))} ({escape(str(payment_status))})
  </div>

  <table>
    <thead><tr><th>Item</th><th>SKU</th><th class="num">Qty</th><th class="num">Unit Price</th><th class="num">Line Total</th></tr></thead>
    <tbody>{items_html}</tbody>
  </table>

  <table class="totals">
    <tr><td>Subtotal</td><td class="num">{_money(order.subtotal)}</td></tr>
    <tr><td>Discount</td><td class="num">-{_money(order.discount_amount)}</td></tr>
    <tr><td>Delivery</td><td class="num">{_money(order.delivery_fee)}</td></tr>
    <tr><td>VAT</td><td class="num">{_money(order.tax)}</td></tr>
    <tr class="grand"><td>Total (NPR)</td><td class="num">{_money(order.total)}</td></tr>
  </table>
</body>
</html>
"""
