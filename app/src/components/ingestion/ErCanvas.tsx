import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import { FileSpreadsheet, Table2 } from 'lucide-react';
import { api } from '@/lib/api';
import type { DatasetView, SpokeMeta } from '@/types/ingestion';

interface Props {
  dataset: DatasetView;
  spokes: SpokeMeta[];
}

const NODE_W = 160;
const NODE_H = 48;
const CANVAS_H = 340;

type Pos = { x: number; y: number };

/** ER 风格流向图：左侧上传文件节点 → 右侧平台 spoke 节点，连线表示映射；节点可拖拽并持久化（US-014）。 */
export default function ErCanvas({ dataset, spokes }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(720);
  const [positions, setPositions] = useState<Record<string, Pos>>(dataset.node_positions || {});
  const [drag, setDrag] = useState<{ id: string; dx: number; dy: number } | null>(null);

  const spokeName = (k: string) => spokes.find((s) => s.key === k)?.name ?? k;
  const fileNodes = dataset.files;
  const usedSpokes = Array.from(new Set(fileNodes.map((f) => f.spoke).filter(Boolean) as string[]));

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(el.clientWidth));
    ro.observe(el);
    setWidth(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  // 默认布局：文件左列、spoke 右列
  const posOf = (id: string, fallback: Pos): Pos => positions[id] ?? fallback;
  const fileFallback = (i: number): Pos => ({ x: 24, y: 24 + i * (NODE_H + 22) });
  const spokeFallback = (i: number): Pos => ({ x: Math.max(260, width - NODE_W - 24), y: 24 + i * (NODE_H + 22) });

  const onPointerDown = (e: ReactPointerEvent, id: string, cur: Pos) => {
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    setDrag({ id, dx: e.clientX - cur.x, dy: e.clientY - cur.y });
  };
  const onPointerMove = (e: ReactPointerEvent) => {
    if (!drag) return;
    const x = Math.max(0, Math.min(width - NODE_W, e.clientX - drag.dx));
    const y = Math.max(0, Math.min(CANVAS_H - NODE_H, e.clientY - drag.dy));
    setPositions((p) => ({ ...p, [drag.id]: { x, y } }));
  };
  const onPointerUp = () => {
    if (!drag) return;
    setDrag(null);
    api.saveDatasetLayout(dataset.id, positions).catch(() => undefined); // 持久化（失败静默）
  };

  // 计算连线（文件右中 → spoke 左中）
  const center = (p: Pos, side: 'r' | 'l'): Pos => ({ x: p.x + (side === 'r' ? NODE_W : 0), y: p.y + NODE_H / 2 });
  const filePos = (i: number, f: typeof fileNodes[number]) => posOf(`file:${f.id}`, fileFallback(i));
  const spokePos = (k: string) => posOf(`spoke:${k}`, spokeFallback(usedSpokes.indexOf(k)));

  return (
    <div
      ref={ref}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      className="relative rounded-xl border border-slate-200 bg-slate-50/60 overflow-hidden select-none"
      style={{ height: CANVAS_H }}
    >
      <svg className="absolute inset-0 w-full h-full pointer-events-none">
        {fileNodes.map((f, i) => {
          if (!f.spoke) return null;
          const a = center(filePos(i, f), 'r');
          const b = center(spokePos(f.spoke), 'l');
          const mx = (a.x + b.x) / 2;
          return (
            <path key={f.id} d={`M ${a.x} ${a.y} C ${mx} ${a.y}, ${mx} ${b.y}, ${b.x} ${b.y}`}
              stroke="#93c5fd" strokeWidth={2} fill="none" />
          );
        })}
      </svg>

      {/* 文件节点 */}
      {fileNodes.map((f, i) => {
        const p = filePos(i, f);
        return (
          <div key={f.id} onPointerDown={(e) => onPointerDown(e, `file:${f.id}`, p)}
            className="absolute flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 shadow-sm cursor-grab active:cursor-grabbing"
            style={{ left: p.x, top: p.y, width: NODE_W, height: NODE_H }}>
            <FileSpreadsheet className="w-4 h-4 text-slate-400 shrink-0" />
            <div className="min-w-0">
              <div className="text-xs font-medium text-slate-700 truncate">{f.filename}</div>
              <div className="text-[10px] text-slate-400">{f.spoke ? spokeName(f.spoke) : '未归类'}</div>
            </div>
          </div>
        );
      })}

      {/* spoke 节点 */}
      {usedSpokes.map((k) => {
        const p = spokePos(k);
        return (
          <div key={k} onPointerDown={(e) => onPointerDown(e, `spoke:${k}`, p)}
            className="absolute flex items-center gap-2 rounded-lg border border-blue-200 bg-blue-50 px-3 shadow-sm cursor-grab active:cursor-grabbing"
            style={{ left: p.x, top: p.y, width: NODE_W, height: NODE_H }}>
            <Table2 className="w-4 h-4 text-blue-500 shrink-0" />
            <div className="text-xs font-medium text-blue-700 truncate">{spokeName(k)}</div>
          </div>
        );
      })}

      {fileNodes.length === 0 && (
        <div className="absolute inset-0 flex items-center justify-center text-slate-400 text-sm">先上传文件再映射</div>
      )}
    </div>
  );
}
