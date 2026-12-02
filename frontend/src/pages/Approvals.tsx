import { Car, CheckSquare, Clock, Square } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Empty, Loading, Money, StatusBadge, StepUp, Tabs, useAction, useLoad } from "../components/ui";
import { get, post } from "../lib/api";
import { dateTime } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { useLiveRefresh } from "../lib/live";
import { useSession } from "../lib/session";

export default function ApprovalsPage() {
  const { t, lang, pick } = useI18n();
  const { me, storeId, isApprover, device } = useSession();
  const navigate = useNavigate();
  const ar = lang === "ar";
  const [tab, setTab] = useState<"pending" | "all">("pending");
  const list = useLoad(() => get<any[]>(`/api/approvals?status=${tab}`), [tab]);
  useLiveRefresh(["approval.created", "approval.decided"], list.reload);
  const { run } = useAction();
  const [decision, setDecision] = useState<null | { ids: number[]; approve: boolean }>(null);
  const [sel, setSel] = useState<Set<number>>(new Set());
  const rows = (list.data || []).filter((a) => !storeId || a.store_id === storeId);
  const decidable = rows.filter((a) => a.can_decide);
  const mine = rows.filter((a) => a.requested_by === me?.user.id);
  const storeName = (id: number) => pick(me?.stores.find((s) => s.id === id));
  const personal = device?.kind === "personal";

  const toggle = (id: number) => setSel((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  return (
    <div className="col" style={{ gap: 16 }}>
      <div className="row between" style={{ flexWrap: "wrap", gap: 10 }}>
        <Tabs value={tab} onChange={setTab} items={[{ id: "pending", label: ar ? "بانتظار القرار" : "Pending" }, { id: "all", label: ar ? "الكل" : "All" }]} />
        {sel.size > 0 && (
          <div className="row">
            <span className="small muted">{sel.size} {ar ? "محدد" : "selected"}</span>
            <button className="btn btn-primary btn-sm" onClick={() => setDecision({ ids: [...sel], approve: true })}>{t("approve")}</button>
            <button className="btn btn-sm" onClick={() => setDecision({ ids: [...sel], approve: false })}>{t("deny")}</button>
          </div>
        )}
      </div>
      {isApprover && !personal && <div className="banner high small">{ar ? "الموافقات تُقبل فقط من جهازك الشخصي المعتمد، وليس من جهاز الكاشير." : "Approvals are accepted only from your own approved personal device, not a cashier device."}</div>}
      {list.loading && !list.data ? <Loading /> : rows.length === 0 ? <Empty title={ar ? "لا توجد طلبات موافقة" : "No approval requests"} /> : (
        <div className="col">
          {rows.map((a) => (
            <div key={a.id} className={`alert-card ${a.status === "pending" ? (["cancel_order", "remove_line", "refund", "cancel_paid", "shortage", "payment_change"].includes(a.type) ? "critical" : "high") : "operational"}`}>
              <span className="stripe" />
              {a.can_decide && <button className="btn btn-ghost icon-btn" onClick={() => toggle(a.id)} aria-label="select">{sel.has(a.id) ? <CheckSquare size={20} /> : <Square size={20} />}</button>}
              <div className="grow">
                <div className="row-wrap"><b>{pick(a.type_label)}</b>{a.order_number && <a onClick={() => navigate(`/orders?open=${a.order_id}`)} style={{ cursor: "pointer" }}>#{a.order_number}</a>}<StatusBadge s={a.status} /><span className="badge">{storeName(a.store_id)}</span></div>
                <div style={{ fontSize: 20, fontWeight: 600, margin: "4px 0" }}><Money v={a.amount} /></div>
                <div className="small text-2">{t("employee")}: <b>{a.requested_by_name}</b> · {ar ? "جهاز" : "device"} {a.requested_device_id} · {dateTime(a.requested_at, lang)}</div>
                <div className="row-wrap small text-2">{a.car_plate && <span className="row"><Car size={13} />{a.car_plate}</span>}{a.minutes_since_kitchen !== null && <span className="row"><Clock size={13} />{ar ? `${a.minutes_since_kitchen} دقيقة بعد طباعة المطبخ` : `${a.minutes_since_kitchen} min after kitchen print`}</span>}</div>
                {a.reason_text && <div className="body" style={{ marginTop: 4 }}>{t("reason")}: {a.reason_text}</div>}
                {a.decided_by_name && <div className="small muted">{ar ? "القرار" : "Decision"}: {a.decided_by_name} · {dateTime(a.decided_at, lang)}{a.decision_note ? ` · ${a.decision_note}` : ""}</div>}
              </div>
              {a.can_decide && (
                <div className="col" style={{ gap: 6 }}>
                  <button className="btn btn-primary btn-sm" onClick={() => setDecision({ ids: [a.id], approve: true })}>{t("approve")}</button>
                  <button className="btn btn-sm" onClick={() => setDecision({ ids: [a.id], approve: false })}>{t("deny")}</button>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
      {mine.length > 0 && tab === "pending" && decidable.length === 0 && <div className="small muted">{ar ? "طلباتك تظهر هنا حتى يتخذ صاحب الصلاحية القرار." : "Your requests stay here until an approver decides."}</div>}
      {decision && (
        <StepUp title={`${decision.approve ? t("approve") : t("deny")} (${decision.ids.length})`} danger={!decision.approve} onClose={() => setDecision(null)}
          onConfirm={async (secret, note) => {
            const r = decision.ids.length === 1
              ? await run(() => post(`/api/approvals/${decision.ids[0]}/decide`, { approve: decision.approve, secret, note }), ar ? "تم حفظ القرار" : "Decision saved")
              : await run(() => post(`/api/approvals/bulk`, { ids: decision.ids, approve: decision.approve, secret, note }), ar ? "تم حفظ القرارات" : "Decisions saved");
            if (r) { setSel(new Set()); list.reload(); }
            return r;
          }} />
      )}
    </div>
  );
}
