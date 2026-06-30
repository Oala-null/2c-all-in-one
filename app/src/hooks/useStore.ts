import { useState, useEffect, useCallback } from 'react';
import { api, setToken, getToken } from '@/lib/api';
import type { PrincipalView } from '@/types/api';

// 演示模式（构建期 VITE_DEMO_MODE=1）：跳过 BFF 登录，注入合成主体，整条 package-audit-flow 走 Mock 自包含。
export const DEMO_MODE =
  import.meta.env.VITE_DEMO_MODE === '1' || import.meta.env.VITE_DEMO_MODE === 'true';
const DEMO_PRINCIPAL: PrincipalView = {
  account_id: 'demo', name: '演示用户', role: 'yljg', kind: 'saas', tenant_id: 'demo',
  can_generate_demo_code: false, balance_tokens: 0, credits: 0,
};

// US-014：会话/主体由 BFF 驱动。token 持久化 localStorage，刷新后 api.me() 恢复。
export interface Store {
  principal: PrincipalView | null;
  ready: boolean; // 会话引导是否完成（避免刷新瞬间误跳登录）
  login: (body: { username: string; password: string }) => Promise<void>;
  registerSaas: (body: { phone?: string; name: string; org?: string; role?: string }) => Promise<void>;
  enterCode: (body: { code: string; phone?: string; organization?: string }) => Promise<void>;
  logout: () => void;
  refreshPrincipal: () => Promise<void>;
}

export function useStore(): Store {
  const [principal, setPrincipal] = useState<PrincipalView | null>(null);
  const [ready, setReady] = useState(false);

  const refreshPrincipal = useCallback(async () => {
    if (DEMO_MODE) {
      setPrincipal(DEMO_PRINCIPAL);
      return;
    }
    if (!getToken()) {
      setPrincipal(null);
      return;
    }
    try {
      setPrincipal(await api.me());
    } catch {
      // token 失效 → 清理
      setToken(null);
      setPrincipal(null);
    }
  }, []);

  // 启动时引导会话
  useEffect(() => {
    (async () => {
      await refreshPrincipal();
      setReady(true);
    })();
  }, [refreshPrincipal]);

  const login = useCallback(
    async (body: { username: string; password: string }) => {
      const res = await api.login(body);
      setToken(res.token);
      await refreshPrincipal();
    },
    [refreshPrincipal],
  );

  const registerSaas = useCallback(
    async (body: { phone?: string; name: string; org?: string; role?: string }) => {
      const res = await api.register(body);
      setToken(res.token);
      await refreshPrincipal();
    },
    [refreshPrincipal],
  );

  const enterCode = useCallback(
    async (body: { code: string; phone?: string; organization?: string }) => {
      const res = await api.enterCode(body);
      setToken(res.token);
      await refreshPrincipal();
    },
    [refreshPrincipal],
  );

  const logout = useCallback(() => {
    setToken(null);
    setPrincipal(null);
  }, []);

  return { principal, ready, login, registerSaas, enterCode, logout, refreshPrincipal };
}
