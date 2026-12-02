import { Coffee, Delete, Hourglass, KeyRound, Languages, LogIn, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { Field, useAction } from "../components/ui";
import { post, tokens } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useSession } from "../lib/session";

export default function LoginPage() {
  const { lang, setLang, pick } = useI18n();
  const { device, deviceStore, signedIn, refreshDevice, lockReason } = useSession();
  const ar = lang === "ar";
  const staffDevice = device?.kind === "pos" || device?.kind === "kds";
  const [mode, setMode] = useState<"pin" | "password">(staffDevice ? "pin" : "password");
  const pending = device?.status === "pending";

  return (
    <div className="center-screen">
      <div className="card auth-card card-pad">
        <div className="row between" style={{ marginBottom: 16 }}>
          <div className="row"><div className="brand-mark"><Coffee size={20} /></div><div><div className="brand-name">{ar ? "سلمى" : "SALMA"}</div><div className="brand-sub">{device?.name}{deviceStore ? ` · ${pick(deviceStore)}` : ""}</div></div></div>
          <button className="btn btn-sm" onClick={() => setLang(ar ? "en" : "ar")}><Languages size={15} />{ar ? "English" : "العربية"}</button>
        </div>
        {lockReason === "idle" && <div className="banner info" style={{ marginBottom: 12 }}><KeyRound size={18} /><div>{ar ? "تم قفل الشاشة بعد عدم الاستخدام. أدخل رقمك السري للمتابعة." : "Screen locked after idle time. Enter your PIN to continue."}</div></div>}
        {pending && staffDevice ? (
          <div className="col" style={{ alignItems: "center", textAlign: "center", padding: "10px 0" }}>
            <div className="empty" style={{ padding: 10 }}><div className="ico"><Hourglass size={24} /></div></div>
            <h2>{ar ? "الجهاز بانتظار اعتماد المالك" : "Waiting for the owner's approval"}</h2>
            <p className="text-2">{ar ? `رقم الجهاز: ${device?.id}. اطلب من المالك اعتماده من الإعدادات ← الأجهزة.` : `Device #${device?.id}. Ask the owner to approve it in Settings → Devices.`}</p>
            <button className="btn" onClick={refreshDevice}><RefreshCw size={16} />{ar ? "تحديث" : "Refresh"}</button>
          </div>
        ) : mode === "pin" ? (
          <PinLogin onDone={signedIn} onPassword={() => setMode("password")} />
        ) : (
          <PasswordLogin onDone={signedIn} pending={pending} onPin={staffDevice ? () => setMode("pin") : undefined} />
        )}
        <div className="divider" />
        <button className="btn btn-ghost btn-sm" onClick={() => {
          if (confirm(ar ? "إزالة تسجيل هذا الجهاز من هذا المتصفح؟" : "Forget this device in this browser?")) { tokens.device = null; tokens.session = null; location.reload(); }
        }}><Trash2 size={14} />{ar ? "تسجيل الجهاز من جديد" : "Register this device again"}</button>
      </div>
    </div>
  );
}

function PinLogin({ onDone, onPassword }: { onDone: (t: string) => Promise<void>; onPassword: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [code, setCode] = useState("");
  const [pin, setPin] = useState("");
  const [stage, setStage] = useState<"code" | "pin">("code");
  const value = stage === "code" ? code : pin;
  const set = stage === "code" ? setCode : setPin;
  const press = (d: string) => set((v) => (v.length < 8 ? v + d : v));
  const submit = async () => {
    if (stage === "code") { if (code) setStage("pin"); return; }
    const r = await run(() => post<{ token: string }>("/api/auth/pin-login", { employee_code: code, pin }));
    if (r) await onDone(r.token);
    else { setPin(""); }
  };
  return (
    <div>
      <h2 style={{ textAlign: "center" }}>{stage === "code" ? (ar ? "رقم الموظف" : "Employee number") : (ar ? "الرقم السري" : "PIN")}</h2>
      <div className="pin-dots">
        {stage === "pin" ? Array.from({ length: Math.max(4, pin.length) }).map((_, i) => <span key={i} className={i < pin.length ? "on" : ""} />)
          : <div className="num" style={{ fontSize: 28, fontWeight: 600, minHeight: 40, letterSpacing: 4 }}>{code || "····"}</div>}
      </div>
      <div className="pinpad">
        {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => <button key={d} onClick={() => press(d)}>{d}</button>)}
        <button onClick={() => (value ? set(value.slice(0, -1)) : setStage("code"))} aria-label="delete"><Delete size={22} /></button>
        <button onClick={() => press("0")}>0</button>
        <button onClick={submit} disabled={busy || !value} style={{ background: "var(--primary)", color: "var(--primary-ink)", borderColor: "var(--primary)" }}><LogIn size={22} /></button>
      </div>
      <div className="row between" style={{ marginTop: 12 }}>
        {stage === "pin" ? <button className="btn btn-ghost btn-sm" onClick={() => { setStage("code"); setPin(""); }}>{ar ? `الموظف ${code} — تغيير` : `Employee ${code} — change`}</button> : <span />}
        <button className="btn btn-ghost btn-sm" onClick={onPassword}><KeyRound size={14} />{ar ? "دخول بكلمة المرور" : "Sign in with password"}</button>
      </div>
    </div>
  );
}

function PasswordLogin({ onDone, pending, onPin }: { onDone: (t: string) => Promise<void>; pending: boolean; onPin?: () => void }) {
  const { lang } = useI18n();
  const ar = lang === "ar";
  const { busy, run } = useAction();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [needTotp, setNeedTotp] = useState(false);
  const submit = async () => {
    try {
      const r = await post<{ token: string }>("/api/auth/login", { username, password, totp_code: totp || null });
      await onDone(r.token);
    } catch (e: any) {
      if (e?.detail?.code === "totp_required") { setNeedTotp(true); return; }
      await run(() => Promise.reject(e));
    }
  };
  return (
    <form className="col" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      {pending && <div className="banner info"><Hourglass size={18} /><div className="small">{ar ? "هذا جهاز جديد. إذا دخل المالك الرئيسي من هنا يُعتمد الجهاز تلقائياً، وغيره ينتظر اعتماد المالك." : "New device. If the Master Owner signs in here it is approved automatically; anyone else waits for approval."}</div></div>}
      <Field label={ar ? "اسم المستخدم" : "Username"}><input className="input input-lg ltr" autoCapitalize="none" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} /></Field>
      <Field label={ar ? "كلمة المرور" : "Password"}><input className="input input-lg ltr" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
      {needTotp && <Field label={ar ? "رمز التحقق (6 أرقام)" : "Verification code"}><input className="input input-lg ltr" inputMode="numeric" autoFocus value={totp} onChange={(e) => setTotp(e.target.value)} /></Field>}
      <button className="btn btn-primary btn-lg btn-block" disabled={busy || !username || !password}><LogIn size={18} />{ar ? "دخول" : "Sign in"}</button>
      {onPin && <button type="button" className="btn btn-ghost btn-sm" onClick={onPin}>{ar ? "الدخول برقم الموظف" : "Use employee PIN"}</button>}
    </form>
  );
}
