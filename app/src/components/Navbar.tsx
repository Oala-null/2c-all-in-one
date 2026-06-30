import { Link, useLocation } from 'react-router-dom';
import { useState, useRef, useEffect } from 'react';
import {
  ShieldCheck,
  ClipboardList,
  ShoppingBag,
  Database,
  Users,
  User,
  LogOut,
  Menu,
  X,
  Ticket,
} from 'lucide-react';
import type { PrincipalView } from '@/types/api';
import { useSharesBalance } from '@/lib/packageMock';
import { DEMO_MODE } from '@/hooks/useStore';

interface NavbarProps {
  principal: PrincipalView | null;
  onLogout: () => void;
}

export default function Navbar({ principal, onLogout }: NavbarProps) {
  const user = principal;
  const shares = useSharesBalance();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setMenuOpen(false);
      }
    };
    if (menuOpen) document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [menuOpen]);

  const navLinks = [
    { to: '/', label: '任务中心', icon: ClipboardList },
    // 病案库 / 数据接入 依赖 BFF，演示模式（自包含 Mock）下隐藏
    ...(DEMO_MODE ? [] : [
      { to: '/patients', label: '病案库', icon: Users },
      { to: '/ingestion', label: '数据接入', icon: Database },
    ]),
    { to: '/store', label: '服务商城', icon: ShoppingBag },
  ];

  const isActive = (path: string) => {
    if (path === '/') return location.pathname === '/';
    return location.pathname.startsWith(path);
  };

  return (
    <nav className="fixed top-0 left-0 right-0 z-50 bg-white border-b border-slate-200 shadow-sm">
      <div className="max-w-7xl mx-auto px-6 h-14 flex items-center justify-between">
        <Link to="/" className="flex items-center gap-2.5 group">
          <div className="w-8 h-8 rounded-lg bg-blue-50 flex items-center justify-center border border-blue-100">
            <ShieldCheck className="w-4.5 h-4.5 text-blue-600" />
          </div>
          <span className="text-slate-800 font-semibold text-base tracking-tight">
            医保智能审核平台
          </span>
        </Link>

        <div className="hidden md:flex items-center gap-1">
          {navLinks.map((link) => (
            <Link
              key={link.to}
              to={link.to}
              className={`flex items-center gap-2 px-3.5 py-2 rounded-lg text-sm font-medium transition-all ${
                isActive(link.to)
                  ? 'text-blue-600 bg-blue-50'
                  : 'text-slate-500 hover:text-slate-700 hover:bg-slate-50'
              }`}
            >
              <link.icon className="w-4 h-4" />
              {link.label}
            </Link>
          ))}
        </div>

        <div className="hidden md:flex items-center gap-2">
          {user ? (
            <>
              <Link to="/account" className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm text-blue-600 bg-blue-50 border border-blue-100 hover:bg-blue-100">
                <Ticket className="w-4 h-4" />
                <span className="font-medium tabular-nums">{shares}</span>
                <span className="text-blue-400 text-xs">份</span>
              </Link>
              <Link
                to="/account"
                className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-sm transition-all ${
                  location.pathname === '/account'
                    ? 'text-blue-600 bg-blue-50'
                    : 'text-slate-500 hover:text-slate-700 hover:bg-slate-50'
                }`}
              >
                <div className="w-6 h-6 rounded-full bg-blue-100 flex items-center justify-center">
                  <User className="w-3.5 h-3.5 text-blue-600" />
                </div>
                <span>{user.name}</span>
              </Link>
              <button
                onClick={onLogout}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-sm text-slate-400 hover:text-slate-600 hover:bg-slate-50 transition-all"
              >
                <LogOut className="w-4 h-4" />
              </button>
            </>
          ) : (
            <Link
              to="/login"
              className="flex items-center gap-2 px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 transition-colors"
            >
              登录
            </Link>
          )}
        </div>

        <button
          onClick={() => setMenuOpen(!menuOpen)}
          className="md:hidden text-slate-500 hover:text-slate-700 p-2"
        >
          {menuOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
        </button>
      </div>

      {menuOpen && (
        <div ref={menuRef} className="md:hidden absolute top-14 left-0 right-0 bg-white border-b border-slate-200 px-6 py-4 space-y-1 shadow-lg">
          {navLinks.map((link) => (
            <Link
              key={link.to}
              to={link.to}
              onClick={() => setMenuOpen(false)}
              className={`flex items-center gap-3 px-4 py-3 rounded-lg text-sm font-medium ${
                isActive(link.to) ? 'text-blue-600 bg-blue-50' : 'text-slate-500 hover:bg-slate-50'
              }`}
            >
              <link.icon className="w-4 h-4" />
              {link.label}
            </Link>
          ))}
          {user && (
            <>
              <Link to="/account" onClick={() => setMenuOpen(false)} className="flex items-center gap-3 px-4 py-3 rounded-lg text-sm text-slate-500 hover:bg-slate-50">
                <User className="w-4 h-4" /> {user.name}
              </Link>
              <button onClick={() => { setMenuOpen(false); onLogout(); }} className="flex items-center gap-3 px-4 py-3 rounded-lg text-sm text-slate-500 hover:bg-slate-50 w-full">
                <LogOut className="w-4 h-4" /> 退出登录
              </button>
            </>
          )}
        </div>
      )}
    </nav>
  );
}
