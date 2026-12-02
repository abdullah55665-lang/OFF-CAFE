"""Fixed vocabularies: rights, roles, order sources, movement types, alert levels."""

# --- Rights -----------------------------------------------------------------
# Operational rights come from the user's role template.
OPERATIONAL_RIGHTS = {
    "pos.sell": ("البيع وإنشاء الطلبات", "Sell and create orders"),
    "orders.view": ("عرض الطلبات والفواتير", "View orders and receipts"),
    "kitchen.view": ("شاشة المطبخ", "Kitchen display"),
    "cash.record": ("تسجيل المصروفات وحركات الدرج", "Record expenses and drawer movements"),
    "consumption.record": ("تسجيل الاستهلاك", "Record consumption"),
    "closing.perform": ("التقفيل اليومي", "Perform daily closing"),
    "closing.review": ("مراجعة التقفيل والتعليق", "Review closing and comment"),
    "reports.view": ("عرض التقارير", "View reports"),
    "alerts.view": ("عرض التنبيهات", "View alerts"),
    "audit.view": ("عرض سجل التدقيق", "View audit log"),
}

# Approval and admin rights are never part of a role. Only the Master Owner
# grants them, to a named person, optionally limited by store, amount, expiry.
APPROVAL_RIGHTS = {
    "approve.cancel_after_kitchen": ("الموافقة على الإلغاء بعد طباعة المطبخ", "Approve cancellation after kitchen print"),
    "approve.refund": ("الموافقة على المرتجع", "Approve refund"),
    "approve.cancel_paid": ("الموافقة على إلغاء فاتورة مدفوعة", "Approve cancelling a paid receipt"),
    "approve.shortage": ("اعتماد العجز", "Clear a cash shortage"),
    "approve.consumption": ("الموافقة على استهلاك فوق المسموح", "Approve consumption above allowance"),
    "approve.discount": ("الموافقة على خصم فوق الحد", "Approve discount above limit"),
    "approve.price_change": ("الموافقة على تغيير الأسعار", "Approve price change"),
    "approve.payment_change": ("الموافقة على تغيير طريقة الدفع", "Approve payment method change"),
    "approve.cashout": ("الموافقة على صرف فوق الحد", "Approve cash-out above limit"),
    "confirm.withdrawal_other": ("تأكيد سحب شريك آخر", "Confirm another partner's withdrawal"),
}
ADMIN_RIGHTS = {
    "devices.register": ("تسجيل الأجهزة", "Register devices"),
    "beneficiaries.manage": ("إدارة قائمة الاستهلاك", "Manage beneficiaries"),
    "employees.manage": ("إدارة الموظفين", "Manage employees"),
    "catalogue.manage": ("إدارة المنيو والأسعار", "Manage menu and prices"),
}
GRANTABLE_RIGHTS = {**APPROVAL_RIGHTS, **ADMIN_RIGHTS}
ALL_RIGHTS = {**OPERATIONAL_RIGHTS, **GRANTABLE_RIGHTS}

ROLES = {
    "master": ("المالك الرئيسي", "Master Owner"),
    "general_manager": ("مدير عام", "General Manager"),
    "store_manager": ("مدير فرع", "Store Manager"),
    "supervisor": ("مشرف", "Supervisor"),
    "cashier": ("كاشير", "Cashier"),
    "kitchen": ("مطبخ", "Kitchen"),
    "accountant": ("محاسب", "Accountant"),
    "auditor": ("مدقق (قراءة فقط)", "Auditor (read-only)"),
}

ROLE_TEMPLATES: dict[str, set[str]] = {
    "master": set(ALL_RIGHTS),
    "general_manager": {"pos.sell", "orders.view", "kitchen.view", "cash.record", "consumption.record",
                        "closing.perform", "closing.review", "reports.view", "alerts.view", "audit.view"},
    "store_manager": {"pos.sell", "orders.view", "kitchen.view", "cash.record", "consumption.record",
                      "closing.perform", "closing.review", "reports.view", "alerts.view"},
    "supervisor": {"pos.sell", "orders.view", "kitchen.view", "cash.record", "consumption.record",
                   "closing.perform", "closing.review", "alerts.view"},
    "cashier": {"pos.sell", "orders.view", "kitchen.view", "cash.record", "consumption.record", "closing.perform"},
    "kitchen": {"kitchen.view"},
    "accountant": {"orders.view", "reports.view"},
    "auditor": {"orders.view", "reports.view", "alerts.view", "audit.view"},
}

# --- Approval types and the right each one needs ------------------------------
APPROVAL_TYPES = {
    "cancel_order": "approve.cancel_after_kitchen",
    "remove_line": "approve.cancel_after_kitchen",
    "refund": "approve.refund",
    "cancel_paid": "approve.cancel_paid",
    "discount": "approve.discount",
    "payment_change": "approve.payment_change",
    "consumption": "approve.consumption",
    "cashout": "approve.cashout",
    "shortage": "approve.shortage",
}

# --- Orders -------------------------------------------------------------------
ORDER_SOURCES = {
    "in_store": ("داخل المحل", "In-store"),
    "drive_thru": ("سيارات", "Drive-through"),
    "talabat": ("طلبات", "Talabat"),
    "noon": ("نون", "Noon"),
    "beanz": ("بينز", "BeanZ"),
    "delivery": ("توصيل مباشر", "Direct delivery"),
    "phone": ("هاتف", "Telephone"),
    "other": ("أخرى", "Other"),
}
PLATFORM_SOURCES = {"talabat", "noon", "beanz"}
PAYMENT_METHODS = {
    "cash": ("كاش", "Cash"),
    "card": ("بطاقة", "Card"),
    "platform": ("دفع المنصة", "Platform payment"),
    "bank": ("تحويل بنكي", "Bank transfer"),
}

# --- Cash movements -----------------------------------------------------------
MOVEMENT_TYPES = {
    "supplier_purchase": ("مشتريات مورد", "Supplier purchase", "out"),
    "supplier_payment": ("سداد رصيد مورد", "Supplier balance payment", "out"),
    "operating_expense": ("مصروف تشغيلي", "Operating expense", "out"),
    "reimbursement": ("تعويض موظف", "Reimbursement", "out"),
    "wage": ("راتب / أجر", "Wage", "out"),
    "overtime": ("أوفر تايم", "Overtime", "out"),
    "advance": ("سلفة", "Salary advance", "out"),
    "float_adjust": ("تعديل فكة", "Change / float adjustment", "out"),
    "withdrawal": ("سحب مالك / شريك", "Owner or partner withdrawal", "out"),
    "pay_in": ("إيداع في الدرج", "Cash pay-in", "in"),
}

ALERT_LEVELS = ("critical", "high", "medium", "operational")

CONSUMPTION_TYPES = {
    "employee_meal": ("وجبة موظف", "Employee meal"),
    "management": ("استهلاك إدارة / مالك", "Management or owner consumption"),
    "complimentary": ("ضيافة معتمدة", "Authorized complimentary"),
    "pay_later": ("حساب شخصي (يدفع لاحقاً)", "Personal account, pay later"),
}

CASH_DENOMINATIONS = ["1000", "500", "200", "100", "50", "20", "10", "5", "1", "0.5", "0.25"]

VAT_RATE_PERCENT = 5
