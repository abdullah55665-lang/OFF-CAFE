import {
  Bell, BookCheck, ChefHat, ClipboardList, Coffee, FileBarChart, Gauge, Languages, LayoutGrid, Lock, LogOut,
  ReceiptText, Settings as SettingsIcon, ShieldCheck, Wallet,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { BrowserRouter, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Loading } from "./components/ui";
import { get, tokens } from "./lib/api";
import { useI18n } from "./lib/i18n";
import { chime, useLive, useLiveRefresh } from "./lib/live";
import { useSession } from "./lib/session";
import { useToast } from "./lib/toast";
import AlertsPage from "./pages/Alerts";
import ApprovalsPage from "./pages/Approvals";
import AuditPage from "./pages/Audit";
import CashPage from "./pages/Cash";
import ClosingPage from "./pages/Closing";
import DashboardPage from "./pages/Dashboard";
import KitchenPage from "./pages/Kitchen";
import LoginPage from "./pages/Login";
import OrdersPage from "./pages/Orders";
import PosPage from "./pages/Pos";
import ReportsPage from "./pages/Reports";
import SettingsPage from "./pages/Settings";
import SetupPage from "./pages/Setup";

type NavItem = { to: string; key: string; icon: React.ReactNode; show: boolean; badge?: number; mobile?: boolean };

export default function App() {
  const { loading, device, me } = useSession();
  if (loading) return <div className="center-screen"><Loading /></div>;
  if (!tokens.device || !device) return <SetupPage />;
  if (!me) return <LoginPage />;
  return (
    <BrowserRouter>
      <Shell />
    </BrowserRouter>
  );
}

function Shell() {
  const { t, lang, setLang, pick } = useI18n();
  const { me, can, canAny, isApprover, logout, storeId, setStoreId, device } = useSession();
  const { connected, subscribe } = useLive();
  const { push } = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const [alertCount, setAlertCount] = useState({ critical: 0, total: 0 });
  const [approvalCount, setApprovalCount] = useState(0);

  const loadCounts = useCallback(async () => {
    try {
      if (canAny("alerts.view")) {
        const a = await get<any[]>("/api/alerts?open_only=true&limit=500");
        setAlertCount({ critical: a.filter((x) => x.level === "critical").length, total: a.length });
      }
      if (isApprover) {
        const ap = await get<any[]>("/api/approvals?status=pending");
        setApprovalCount(ap.filter((x) => x.can_decide).length);
      }
    } catch { /* ignore */ }
  }, [canAny, isApprover]);
  useEffect(() => { loadCounts(); }, [loadCounts]);
  useLiveRefresh(["alert.created", "alert.updated", "approval.created", "approval.decided"], loadCounts);

  // Global live notifications: new orders, serious alerts, approvals.
  useEffect(() => subscribe(["order.created", "alert.created", "approval.created"], (e) => {
    if (e.type === "order.created" && canAny("orders.view") && e.data?.device_id !== device?.id) {
      chime("order");
      const src = pick(e.data.source_label);
      push({ kind: "order", title: `${t("new_order_arrived")} #${e.data.number}`, body: `${src}${e.data.car_plate ? " · " + e.data.car_plate : ""}`, onClick: () => navigate(`/orders?open=${e.data.id}`) });
    }
    if (e.type === "alert.created" && canAny("alerts.view") && (e.data.level === "critical" || e.data.level === "high")) {
      chime("alert");
      push({ kind: e.data.level, title: pick({ ar: e.data.title_ar, en: e.data.title_en }), body: lang === "ar" ? e.data.body_ar : e.data.body_en, onClick: () => navigate("/alerts") });
    }
  }), [subscribe, canAny, device?.id, push, pick, t, navigate, lang]);

  const isStaffDevice = device?.kind === "pos" || device?.kind === "kds";
  const items: NavItem[] = useMemo(() => [
    { to: "/dashboard", key: "dashboard", icon: <Gauge size={19} />, show: canAny("reports.view"), mobile: true },
    { to: "/pos", key: "pos", icon: <LayoutGrid size={19} />, show: can("pos.sell") && device?.kind !== "personal", mobile: true },
    { to: "/orders", key: "orders", icon: <ReceiptText size={19} />, show: canAny("orders.view"), mobile: true },
    { to: "/kitchen", key: "kitchen", icon: <ChefHat size={19} />, show: canAny("kitchen.view") && device?.kind !== "personal" },
    { to: "/cash", key: "cash", icon: <Wallet size={19} />, show: can("cash.record") || !!me?.user.is_partner },
    { to: "/closing", key: "closing", icon: <ClipboardList size={19} />, show: canAny("closing.perform") || canAny("reports.view"), mobile: true },
    { to: "/approvals", key: "approvals", icon: <BookCheck size={19} />, show: isApprover || can("pos.sell"), badge: approvalCount, mobile: isApprover },
    { to: "/alerts", key: "alerts", icon: <Bell size={19} />, show: canAny("alerts.view"), badge: alertCount.critical || undefined, mobile: true },
    { to: "/reports", key: "reports", icon: <FileBarChart size={19} />, show: canAny("reports.view") },
    { to: "/audit", key: "audit", icon: <ShieldCheck size={19} />, show: canAny("audit.view") },
    { to: "/settings", key: "settings", icon: <SettingsIcon size={19} />, show: !!me?.user.is_master || canAny("employees.manage") || canAny("devices.register") || canAny("catalogue.manage") || canAny("beneficiaries.manage") },
  ], [can, canAny, isApprover, approvalCount, alertCount, me, device]);
  const visible = items.filter((i) => i.show);
  const home = visible[0]?.to || "/orders";
  const current = visible.find((i) => location.pathname.startsWith(i.to));
  const stores = me?.stores || [];
  const showStorePicker = !isStaffDevice && stores.length > 1;

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Coffee size={20} /></div>
          <div><div className="brand-name">{t("app")}</div><div className="brand-sub">{t("tagline")}</div></div>
        </div>
        <nav className="nav">
          {visible.map((i) => (
            <NavLink key={i.to} to={i.to} className={({ isActive }) => (isActive ? "active" : "")}>
              {i.icon}<span>{t(i.key)}</span>{i.badge ? <span className="count">{i.badge}</span> : null}
            </NavLink>
          ))}
        </nav>
        <div className="nav-foot">
          <div className="row small"><span className={`live-dot ${connected ? "on" : ""}`} /><span className="muted">{connected ? t("live") : t("offline")}</span></div>
          <div className="row">
            <div className="grow"><div style={{ fontWeight: 600 }} className="ellipsis">{me?.user.full_name}</div><div className="small muted ellipsis">{device?.name}</div></div>
          </div>
          <div className="row">
            <button className="btn btn-sm grow" onClick={() => setLang(lang === "ar" ? "en" : "ar")}><Languages size={15} />{t("language")}</button>
            <button className="btn btn-sm" onClick={logout} title={t("logout")} aria-label={t("logout")}>{isStaffDevice ? <Lock size={15} /> : <LogOut size={15} />}</button>
          </div>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <div className="title">{current ? t(current.key) : t("app")}</div>
          <div className="spacer" />
          {showStorePicker && (
            <select className="input store-select" value={storeId ?? ""} onChange={(e) => setStoreId(e.target.value ? Number(e.target.value) : null)} aria-label={t("store")}>
              <option value="">{t("all_stores")}</option>
              {stores.map((s) => <option key={s.id} value={s.id}>{pick(s)}</option>)}
            </select>
          )}
          {isStaffDevice && <span className="badge primary hide-mobile">{pick(stores.find((s) => s.id === device?.store_id))}</span>}
          <span className={`live-dot ${connected ? "on" : ""} show-mobile`} title={connected ? t("live") : t("offline")} />
          {canAny("alerts.view") && (
            <button className="btn btn-ghost icon-btn" onClick={() => navigate("/alerts")} aria-label={t("alerts")} style={{ position: "relative" }}>
              <Bell size={20} />
              {alertCount.critical > 0 && <span className="count" style={{ position: "absolute", top: 2, insetInlineEnd: 0 }}>{alertCount.critical}</span>}
            </button>
          )}
          <button className="btn btn-ghost icon-btn show-mobile" onClick={() => setLang(lang === "ar" ? "en" : "ar")} aria-label={t("language")}><Languages size={19} /></button>
          <button className="btn btn-ghost icon-btn show-mobile" onClick={logout} aria-label={t("logout")}>{isStaffDevice ? <Lock size={19} /> : <LogOut size={19} />}</button>
        </header>
        {me?.mfa_setup_required && location.pathname !== "/settings" && (
          <div className="content" style={{ paddingBottom: 0 }}>
            <div className="banner high"><ShieldCheck size={18} /><div className="grow"><div className="t">{lang === "ar" ? "فعّل التحقق بخطوتين لحسابك" : "Turn on two-step verification"}</div><div className="d small">{lang === "ar" ? "حسابك يملك كل الصلاحيات. فعّل رمز التحقق من تطبيق المصادقة لحمايته." : "Your account holds every right. Protect it with an authenticator code."}</div></div><button className="btn btn-sm" onClick={() => navigate("/settings?tab=security")}>{t("settings")}</button></div>
          </div>
        )}
        <main className="content">
          <Routes>
            <Route path="/" element={<Navigate to={home} replace />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/pos" element={<PosPage />} />
            <Route path="/orders" element={<OrdersPage />} />
            <Route path="/kitchen" element={<KitchenPage />} />
            <Route path="/cash" element={<CashPage />} />
            <Route path="/closing" element={<ClosingPage />} />
            <Route path="/closing/:id" element={<ClosingPage />} />
            <Route path="/approvals" element={<ApprovalsPage />} />
            <Route path="/alerts" element={<AlertsPage />} />
            <Route path="/alerts/:id" element={<AlertsPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/audit" element={<AuditPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to={home} replace />} />
          </Routes>
        </main>
      </div>
      <nav className="bottom-nav">
        {visible.filter((i) => i.mobile).slice(0, 5).map((i) => (
          <NavLink key={i.to} to={i.to} className={({ isActive }) => (isActive ? "active" : "")}>
            {i.icon}<span>{t(i.key)}</span>{i.badge ? <span className="count dot">{i.badge}</span> : null}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
