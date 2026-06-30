import { Routes, Route, Navigate } from 'react-router-dom';
import { useStore } from '@/hooks/useStore';
import Layout from '@/components/Layout';
import TaskCenterPage from '@/pages/TaskCenterPage';
import PatientsPage from '@/pages/PatientsPage';
import StorePage from '@/pages/StorePage';
import LoginPage from '@/pages/LoginPage';
import TaskDetailPage from '@/pages/TaskDetailPage';
import PaymentPage from '@/pages/PaymentPage';
import AccountPage from '@/pages/AccountPage';
import IngestionPage from '@/pages/IngestionPage';
import IngestionWizardPage from '@/pages/IngestionWizardPage';

function App() {
  const store = useStore();

  // 会话引导未完成前不渲染路由，避免刷新瞬间误跳登录
  if (!store.ready) {
    return (
      <div className="min-h-screen flex items-center justify-center text-slate-400 text-sm">
        加载中…
      </div>
    );
  }

  const authed = !!store.principal;

  return (
    <Routes>
      <Route element={<Layout store={store} />}>
        <Route path="/" element={authed ? <TaskCenterPage store={store} /> : <Navigate to="/login" />} />
        <Route path="/patients" element={authed ? <PatientsPage store={store} /> : <Navigate to="/login" />} />
        <Route path="/store" element={<StorePage store={store} />} />
        <Route path="/ingestion" element={authed ? <IngestionPage /> : <Navigate to="/login" />} />
        <Route path="/ingestion/:id" element={authed ? <IngestionWizardPage /> : <Navigate to="/login" />} />
        <Route path="/task/:id" element={authed ? <TaskDetailPage store={store} /> : <Navigate to="/login" />} />
        <Route path="/payment" element={authed ? <PaymentPage store={store} /> : <Navigate to="/login" />} />
        <Route path="/account" element={authed ? <AccountPage store={store} /> : <Navigate to="/login" />} />
      </Route>
      <Route path="/login" element={authed ? <Navigate to="/" /> : <LoginPage store={store} />} />
    </Routes>
  );
}

export default App;
