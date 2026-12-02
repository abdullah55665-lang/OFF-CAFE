import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

export type Lang = "ar" | "en";

// Arabic is the default. Keys are short; values are [ar, en].
const T: Record<string, [string, string]> = {
  app: ["سلمى", "SALMA"],
  tagline: ["إدارة المطاعم والرقابة المالية", "Restaurant control"],
  dashboard: ["لوحة المالك", "Owner dashboard"],
  pos: ["البيع", "Sell"],
  orders: ["الطلبات والفواتير", "Orders & receipts"],
  kitchen: ["المطبخ", "Kitchen"],
  cash: ["الصندوق والمصروفات", "Cash & expenses"],
  closing: ["التقفيل اليومي", "Daily closing"],
  approvals: ["الموافقات", "Approvals"],
  alerts: ["التنبيهات", "Alerts"],
  reports: ["التقارير", "Reports"],
  audit: ["سجل التدقيق", "Audit log"],
  settings: ["الإعدادات", "Settings"],
  logout: ["تسجيل الخروج", "Sign out"],
  lock: ["قفل الشاشة", "Lock"],
  language: ["English", "العربية"],
  aed: ["درهم", "AED"],
  save: ["حفظ", "Save"],
  cancel: ["إلغاء", "Cancel"],
  close: ["إغلاق", "Close"],
  confirm: ["تأكيد", "Confirm"],
  approve: ["موافقة", "Approve"],
  deny: ["رفض", "Deny"],
  search: ["بحث", "Search"],
  loading: ["جاري التحميل…", "Loading…"],
  live: ["مباشر", "Live"],
  offline: ["غير متصل", "Offline"],
  today: ["اليوم", "Today"],
  all_stores: ["كل المطاعم", "All stores"],
  net_sales: ["صافي المبيعات", "Net sales"],
  gross_sales: ["إجمالي المبيعات", "Gross sales"],
  cash_sales: ["كاش", "Cash"],
  card_sales: ["بطاقة", "Card"],
  platform_sales: ["المنصات", "Platforms"],
  refunds: ["المرتجعات", "Refunds"],
  discounts: ["الخصومات", "Discounts"],
  consumption: ["الاستهلاك", "Consumption"],
  expenses: ["المصروفات", "Expenses"],
  withdrawals: ["سحوبات الملاك", "Owner withdrawals"],
  orders_count: ["عدد الطلبات", "Orders"],
  pending_approvals: ["موافقات معلقة", "Pending approvals"],
  open_orders: ["طلبات مفتوحة", "Open orders"],
  active_staff: ["موظفون في الوردية", "Staff on shift"],
  cancelled: ["ملغي", "Cancelled"],
  expected_cash: ["المتوقع في الدرج", "Expected in drawer"],
  counted_cash: ["المعدود", "Counted"],
  variance: ["الفرق", "Variance"],
  step_up_title: ["تأكيد بالرقم السري", "Confirm with your PIN"],
  step_up_hint: ["أدخل رقمك السري أو كلمة المرور لتأكيد القرار", "Enter your PIN or password to confirm"],
  reason: ["السبب", "Reason"],
  note: ["ملاحظة", "Note"],
  amount: ["المبلغ", "Amount"],
  status: ["الحالة", "Status"],
  employee: ["الموظف", "Employee"],
  device: ["الجهاز", "Device"],
  time: ["الوقت", "Time"],
  store: ["المطعم", "Store"],
  source: ["المصدر", "Source"],
  car: ["السيارة", "Car"],
  total: ["الإجمالي", "Total"],
  nothing_here: ["لا يوجد شيء هنا حالياً", "Nothing here yet"],
  new_order_arrived: ["وصل طلب جديد", "New order"],
};

const STATUS: Record<string, [string, string]> = {
  draft: ["مسودة", "Draft"],
  in_kitchen: ["في المطبخ", "In kitchen"],
  paid: ["مدفوع", "Paid"],
  completed: ["مكتمل", "Completed"],
  cancelled: ["ملغي", "Cancelled"],
  refunded: ["مسترجع", "Refunded"],
  consumption: ["استهلاك", "Consumption"],
  pending: ["بانتظار القرار", "Pending"],
  approved: ["تمت الموافقة", "Approved"],
  denied: ["مرفوض", "Denied"],
  new: ["جديد", "New"],
  preparing: ["قيد التحضير", "Preparing"],
  ready: ["جاهز", "Ready"],
  done: ["تم التسليم", "Done"],
  recorded: ["مسجل", "Recorded"],
  pending_approval: ["بانتظار الموافقة", "Awaiting approval"],
  unconfirmed: ["غير مؤكد", "Unconfirmed"],
  confirmed: ["مؤكد", "Confirmed"],
  submitted_ok: ["مطابق", "Balanced"],
  submitted_shortage: ["عجز — بانتظار المالك", "Shortage — pending owner"],
  submitted_surplus: ["زيادة — بانتظار المالك", "Surplus — pending owner"],
  submitted_exceptions: ["استثناءات — بانتظار المالك", "Exceptions — pending owner"],
  acknowledged: ["معتمد", "Acknowledged"],
  superseded: ["نسخة قديمة", "Superseded"],
  open: ["مفتوح", "Open"],
  closed: ["مقفل", "Closed"],
  unclosed: ["لم يُقفل", "Not closed"],
  queued: ["بانتظار الطباعة", "Queued"],
  sent_to_printer: ["أُرسل للطابعة", "Sent to printer"],
  failed: ["فشلت الطباعة", "Print failed"],
  active: ["فعال", "Active"],
  removed: ["محذوف", "Removed"],
  pending_removal: ["حذف بانتظار الموافقة", "Removal pending"],
  waste: ["إعادة تحضير", "Remake"],
};

export const LEVELS: Record<string, [string, string]> = {
  critical: ["حرج", "Critical"],
  high: ["مهم", "High"],
  medium: ["متوسط", "Medium"],
  operational: ["تشغيلي", "Operational"],
};

type Ctx = { lang: Lang; setLang: (l: Lang) => void; t: (k: string) => string; st: (s: string) => string; pick: (pair: any) => string };
const I18n = createContext<Ctx>(null as any);

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => {
    try { return (localStorage.getItem("salma.lang") as Lang) || "ar"; } catch { return "ar"; }
  });
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  }, [lang]);
  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    try { localStorage.setItem("salma.lang", l); } catch { /* ignore */ }
  }, []);
  const value = useMemo<Ctx>(() => {
    const i = lang === "ar" ? 0 : 1;
    return {
      lang, setLang,
      t: (k) => (T[k] ? T[k][i] : k),
      st: (s) => (STATUS[s] ? STATUS[s][i] : s),
      pick: (pair) => {
        if (!pair) return "";
        if (Array.isArray(pair)) return pair[i] ?? pair[0];
        if (typeof pair === "object") return (lang === "ar" ? pair.ar ?? pair.name_ar ?? pair.title_ar : pair.en ?? pair.name_en ?? pair.title_en) ?? "";
        return String(pair);
      },
    };
  }, [lang, setLang]);
  return <I18n.Provider value={value}>{children}</I18n.Provider>;
}

export const useI18n = () => useContext(I18n);
