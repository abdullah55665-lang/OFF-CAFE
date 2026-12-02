import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, get, onAuthError, post, tokens } from "./api";

export type Store = { id: number; code: string; name_ar: string; name_en: string; sales_source: string; [k: string]: any };
export type Me = {
  user: { id: number; full_name: string; role: string; is_master: boolean; is_partner: boolean; language: string; totp_enabled: boolean; employee_code: string; username?: string };
  rights: Record<string, string[]>;
  stores: Store[];
  device: { id: number; name: string; kind: string; store_id: number | null; status: string; owner_user_id: number | null } | null;
  session: { id: string; method: string; store_id: number | null } | null;
  mfa_setup_required: boolean;
  idle_minutes: number;
};
export type Device = { id: number; name: string; kind: string; store_id: number | null; status: string; owner_user_id: number | null };

type Ctx = {
  me: Me | null;
  device: Device | null;
  deviceStore: Store | null;
  loading: boolean;
  storeId: number | null;
  setStoreId: (id: number | null) => void;
  can: (right: string, storeId?: number | null) => boolean;
  canAny: (right: string) => boolean;
  isApprover: boolean;
  refresh: () => Promise<void>;
  refreshDevice: () => Promise<void>;
  signedIn: (token: string) => Promise<void>;
  logout: () => Promise<void>;
  lockReason: string | null;
};

const SessionCtx = createContext<Ctx>(null as any);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [device, setDevice] = useState<Device | null>(null);
  const [deviceStore, setDeviceStore] = useState<Store | null>(null);
  const [loading, setLoading] = useState(true);
  const [storeId, setStoreIdState] = useState<number | null>(() => {
    try { const v = localStorage.getItem("salma.store"); return v ? Number(v) : null; } catch { return null; }
  });
  const [lockReason, setLockReason] = useState<string | null>(null);

  const setStoreId = useCallback((id: number | null) => {
    setStoreIdState(id);
    try { id === null ? localStorage.removeItem("salma.store") : localStorage.setItem("salma.store", String(id)); } catch { /* */ }
  }, []);

  const refreshDevice = useCallback(async () => {
    if (!tokens.device) { setDevice(null); return; }
    try {
      const d = await get<{ device: Device | null; store: Store | null }>("/api/devices/me");
      if (!d.device) tokens.device = null;
      setDevice(d.device);
      setDeviceStore(d.store);
    } catch { /* offline: keep last */ }
  }, []);

  const refresh = useCallback(async () => {
    if (!tokens.session) { setMe(null); return; }
    try {
      const m = await get<Me>("/api/auth/me");
      setMe(m);
      setLockReason(null);
      if (m.device?.store_id) setStoreId(m.device.store_id);
      else if (!storeId && m.stores.length === 1) setStoreId(m.stores[0].id);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { tokens.session = null; setMe(null); }
    }
  }, [setStoreId, storeId]);

  useEffect(() => {
    (async () => { await refreshDevice(); await refresh(); setLoading(false); })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => onAuthError((_s, d) => {
    if (!tokens.session) return;
    tokens.session = null;
    setMe(null);
    setLockReason(d?.code === "idle_locked" ? "idle" : "expired");
  }), []);

  // Staff screens lock themselves after idle time (ACC-02).
  const lastActivity = useRef(Date.now());
  useEffect(() => {
    const bump = () => { lastActivity.current = Date.now(); };
    window.addEventListener("pointerdown", bump);
    window.addEventListener("keydown", bump);
    const iv = window.setInterval(() => {
      if (me?.session?.method === "pin" && Date.now() - lastActivity.current > (me.idle_minutes || 15) * 60000) {
        post("/api/auth/logout").catch(() => {});
        tokens.session = null;
        setMe(null);
        setLockReason("idle");
      }
    }, 20000);
    const hb = window.setInterval(() => { if (tokens.device) post("/api/devices/heartbeat").catch(() => {}); }, 60000);
    return () => { window.removeEventListener("pointerdown", bump); window.removeEventListener("keydown", bump); clearInterval(iv); clearInterval(hb); };
  }, [me]);

  const signedIn = useCallback(async (token: string) => {
    tokens.session = token;
    await refreshDevice();
    await refresh();
  }, [refresh, refreshDevice]);

  const logout = useCallback(async () => {
    try { await post("/api/auth/logout"); } catch { /* */ }
    tokens.session = null;
    setMe(null);
    setLockReason(null);
  }, []);

  const value = useMemo<Ctx>(() => {
    const can = (right: string, sid?: number | null) => {
      if (!me) return false;
      if (me.user.is_master) return true;
      const id = sid ?? storeId;
      if (id) return (me.rights[String(id)] || []).includes(right);
      return Object.values(me.rights).some((r) => r.includes(right));
    };
    const canAny = (right: string) => !!me && (me.user.is_master || Object.values(me.rights).some((r) => r.includes(right)));
    const isApprover = !!me && (me.user.is_master || Object.values(me.rights).some((r) => r.some((x) => x.startsWith("approve."))));
    return { me, device, deviceStore, loading, storeId, setStoreId, can, canAny, isApprover, refresh, refreshDevice, signedIn, logout, lockReason };
  }, [me, device, deviceStore, loading, storeId, setStoreId, refresh, refreshDevice, signedIn, logout, lockReason]);

  return <SessionCtx.Provider value={value}>{children}</SessionCtx.Provider>;
}

export const useSession = () => useContext(SessionCtx);
