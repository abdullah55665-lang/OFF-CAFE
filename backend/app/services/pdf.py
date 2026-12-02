"""Closing PDF in the familiar paper order, Arabic (RTL) and English (section 10.8)."""
from html import escape

from sqlalchemy.orm import Session

from ..models import Closing, Store
from .closing import closing_view


def _m(v) -> str:
    return "—" if v in (None, "") else escape(str(v))


def closing_html(db: Session, store: Store, closing: Closing) -> str:
    v = closing_view(db, store, closing, reveal=True)
    f = v["figures"]
    reg = v["registers"]
    outs = "".join(
        f"<tr><td>{i}</td><td>{escape(r['type_label'][0])}<br><small>{escape(r['type_label'][1])}</small></td>"
        f"<td>{escape(r.get('supplier_name') or r.get('person_name') or r.get('description') or '')}</td>"
        f"<td>{_m(r['payment_method'])}</td><td class=n>{_m(r['amount'])}</td><td>{_m(r['status'])}</td></tr>"
        for i, r in enumerate(reg["cash_outs"], 1))
    cons = "".join(
        f"<tr><td>{i}</td><td>{escape(c['beneficiary'] or '')}</td><td>{escape(c['items'] or '')}</td>"
        f"<td class=n>{_m(c['amount'])}</td><td>{_m(c['status'])}</td></tr>"
        for i, c in enumerate(reg["consumption"], 1))
    machines = "".join(
        f"<tr><td>{escape(m['name'])}</td><td class=n>{_m(m.get('z_total'))}</td><td class=n>{_m(m.get('z_count'))}</td>"
        f"<td class=n>{_m(m.get('recorded_total'))}</td></tr>" for m in f.get("machines", []))
    plats = "".join(
        f"<tr><td>{escape(p['label'][0])}</td><td class=n>{_m(p.get('entered_total'))}</td>"
        f"<td class=n>{_m(p.get('entered_count'))}</td><td class=n>{_m(p.get('recorded_total'))}</td></tr>"
        for p in f.get("platforms", []))
    receipts = "".join(
        f"<tr><td>{i}</td><td>{escape(r['receipt_number'])}</td><td>{escape(str(r.get('order_number') or ''))}</td>"
        f"<td>{escape(str(r['time'])[11:16])}</td><td>{escape(str(r.get('source') or r.get('kind')))}</td>"
        f"<td>{escape(r.get('employee') or '')}</td><td>{escape(r.get('car_plate') or '')}</td>"
        f"<td class=n>{_m(r['amount'])}</td><td>{escape(', '.join(m or '' for m in r.get('methods') or []))}</td></tr>"
        for i, r in enumerate(reg["receipts"], 1))
    return f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<style>
@page {{ size: A4; margin: 14mm; @bottom-center {{ content: "SALMA · " counter(page) "/" counter(pages); font-size: 8pt; color:#888 }} }}
body {{ font-family: "Noto Sans Arabic", "DejaVu Sans", sans-serif; font-size: 9.5pt; color: #1f2a2a; }}
h1 {{ font-size: 16pt; margin: 0 0 2mm; color: #2f5d57; }}
h2 {{ font-size: 11pt; margin: 6mm 0 2mm; color: #2f5d57; border-bottom: 1px solid #cfdcd8; padding-bottom: 1mm; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ border: 1px solid #d9e2df; padding: 1.4mm 2mm; text-align: right; vertical-align: top; }}
th {{ background: #eef4f2; font-weight: 600; }}
td.n {{ direction: ltr; text-align: left; font-variant-numeric: tabular-nums; }}
.grid {{ display: flex; gap: 4mm; }} .grid > div {{ flex: 1; }}
.k {{ color: #5b6b68; }} .big {{ font-size: 13pt; font-weight: 700; }}
.bad {{ color: #b3261e; }} .ok {{ color: #2e7d32; }}
small {{ color: #6b7a77; }}
.page {{ page-break-before: always; }}
</style></head><body>
<h1>{escape(store.name_ar)} — {escape(store.name_en)}</h1>
<div class="k">التاريخ / Date: <b>{v['business_date']}</b> · نسخة {v['version']} · الحالة / Status: {escape(v['status'])}</div>

<h2>فواتير اليوم — Cash-outs</h2>
<table><tr><th>#</th><th>النوع</th><th>التفاصيل</th><th>الدفع</th><th>السعر</th><th>الحالة</th></tr>{outs or '<tr><td colspan=6>—</td></tr>'}
<tr><th colspan=4>الإجمالي (نقدي) / Total cash</th><th class=n>{_m(f.get('cashouts'))}</th><th></th></tr></table>

<h2>مبيعات اليوم (الاستهلاك بالأسماء) — Named consumption</h2>
<table><tr><th>#</th><th>الاسم</th><th>الأصناف</th><th>السعر</th><th>الحالة</th></tr>{cons or '<tr><td colspan=5>—</td></tr>'}
<tr><th colspan=3>الإجمالي / Total</th><th class=n>{_m(f.get('consumption_total'))}</th><th></th></tr></table>

<div class="grid">
<div><h2>صافي المبيعات — Net sales</h2>
<table>
<tr><td>إجمالي المبيعات / Gross</td><td class=n>{_m(f.get('gross_sales'))}</td></tr>
<tr><td>الخصومات / Discounts</td><td class=n>{_m(f.get('discounts'))}</td></tr>
<tr><td>المرتجعات / Refunds</td><td class=n>{_m(f.get('refunds'))}</td></tr>
<tr><th>صافي مبيع اليوم / Net sales</th><th class=n>{_m(f.get('net_sales'))}</th></tr>
<tr><td>كاش / Cash</td><td class=n>{_m(f.get('cash_sales'))}</td></tr>
<tr><td>بطاقة / Card</td><td class=n>{_m(f.get('card_sales'))}</td></tr>
<tr><td>منصات / Platforms</td><td class=n>{_m(f.get('platform_sales'))}</td></tr>
<tr><td>ضريبة 5% / VAT</td><td class=n>{_m(f.get('vat'))}</td></tr>
<tr><td>المكتوب / Declared</td><td class=n>{_m(v.get('declared_net_sales'))}</td></tr>
</table></div>
<div><h2>الدرج — Cash drawer</h2>
<table>
<tr><td>داخل الدرج أمس / Opening</td><td class=n>{_m(f.get('opening_cash'))}</td></tr>
<tr><td>+ مبيعات كاش / Cash sales</td><td class=n>{_m(f.get('cash_sales'))}</td></tr>
<tr><td>+ إيداعات / Pay-ins</td><td class=n>{_m(f.get('payins'))}</td></tr>
<tr><td>− مرتجعات كاش / Cash refunds</td><td class=n>{_m(f.get('cash_refunds'))}</td></tr>
<tr><td>− فواتير اليوم / Cash-outs</td><td class=n>{_m(f.get('cashouts'))}</td></tr>
<tr><td>− سحوبات مؤكدة / Confirmed withdrawals</td><td class=n>{_m(f.get('withdrawals_confirmed'))}</td></tr>
<tr><th>المتوقع / Expected</th><th class=n>{_m(f.get('expected_cash'))}</th></tr>
<tr><th>داخل الدرج الآن / Counted</th><th class=n>{_m(f.get('counted_cash'))}</th></tr>
<tr><th>الفرق / Variance</th><th class="n {'bad' if str(f.get('variance','0')).startswith('-') else 'ok'}">{_m(f.get('variance'))}</th></tr>
<tr><td>سحوبات غير مؤكدة / Unconfirmed</td><td class=n>{_m(f.get('withdrawals_unconfirmed'))}</td></tr>
</table></div></div>

<h2>ماكينة — Card machines (Z)</h2>
<table><tr><th>الماكينة</th><th>تقرير Z</th><th>عدد العمليات</th><th>المسجل في النظام</th></tr>{machines or '<tr><td colspan=4>—</td></tr>'}</table>

<h2>المنصات — Delivery platforms</h2>
<table><tr><th>المنصة</th><th>إجمالي الجهاز</th><th>عدد الطلبات</th><th>المسجل</th></tr>{plats}</table>

<h2>ملاحظات — Notes</h2>
<div>{escape(v.get('explanation') or '—')}</div>

<h2>التوقيع — Signature</h2>
<table><tr><td>أرسله / Submitted by: {escape(v.get('submitted_by') or '—')}<br><small>{_m(v.get('submitted_at'))}</small></td>
<td>اعتمده / Acknowledged by: {escape(v.get('acknowledged_by') or '—')}<br><small>{_m(v.get('acknowledged_at'))}</small></td></tr></table>

<div class="page"></div>
<h2>سجل الفواتير — Receipt register</h2>
<table><tr><th>#</th><th>الفاتورة</th><th>الطلب</th><th>الوقت</th><th>المصدر</th><th>الموظف</th><th>السيارة</th><th>المبلغ</th><th>الدفع</th></tr>
{receipts or '<tr><td colspan=9>—</td></tr>'}</table>
</body></html>"""


def closing_pdf(db: Session, store: Store, closing: Closing) -> bytes:
    from weasyprint import HTML

    return HTML(string=closing_html(db, store, closing)).write_pdf()
