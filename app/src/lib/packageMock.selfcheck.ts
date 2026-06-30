// 运行：npx vite-node src/lib/packageMock.selfcheck.ts
// 校验纯函数逻辑（哈希确定性 / EDA PII 识别 / 规则脱敏 / 份数计价）。需 localStorage stub。
import { selfCheck } from './packageMock';

// Node 环境无 localStorage —— 极简内存 stub（self-check 只触到 EDA/脱敏/计价，不触 codes/tasks）。
if (typeof (globalThis as { localStorage?: unknown }).localStorage === 'undefined') {
  const store = new Map<string, string>();
  (globalThis as { localStorage: unknown }).localStorage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
  };
}

selfCheck();
