import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import Navbar from './Navbar';
import type { Store } from '@/hooks/useStore';

interface LayoutProps {
  store: Store;
}

export default function Layout({ store }: LayoutProps) {
  const location = useLocation();
  const navigate = useNavigate();
  const isAuthPage = location.pathname === '/login' || location.pathname === '/register';

  return (
    <div className="min-h-screen bg-slate-50">
      {!isAuthPage && (
        <Navbar
          principal={store.principal}
          onLogout={() => {
            store.logout();
            navigate('/login');
          }}
        />
      )}
      <main>
        <Outlet />
      </main>
    </div>
  );
}
