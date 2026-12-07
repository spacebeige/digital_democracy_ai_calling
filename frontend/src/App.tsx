import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './auth/AuthContext';
import { Layout } from './components/Layout';
import { ProtectedRoute } from './components/ProtectedRoute';
import { CitizenPortalPage } from './pages/CitizenPortalPage';
import { AdminPage } from './pages/AdminPage';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { CampaignsPage } from './pages/CampaignsPage';
import { ContactsPage } from './pages/ContactsPage';
import { DashboardPage } from './pages/DashboardPage';
import { GrievancesPage } from './pages/GrievancesPage';
import { LoginPage } from './pages/LoginPage';
import { SmsOperationsPage } from './pages/SmsOperationsPage';
import { VoiceOperationsPage } from './pages/VoiceOperationsPage';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10000,
      retry: 1,
    },
  },
});

function HomeRedirect() {
  const { user } = useAuth();
  if (user?.role === 'CITIZEN') {
    return <Navigate to="/citizen" replace />;
  }
  return <DashboardPage />;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <Layout>
                    <HomeRedirect />
                  </Layout>
                </ProtectedRoute>
              }
            />
            <Route
              path="/voice"
              element={
                <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'ANALYST']}>
                  <Layout>
                    <VoiceOperationsPage />
                  </Layout>
                </ProtectedRoute>
              }
            />
            <Route
              path="/sms"
              element={
                <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'ANALYST']}>
                  <Layout>
                    <SmsOperationsPage />
                  </Layout>
                </ProtectedRoute>
              }
            />
            <Route
              path="/citizen"
              element={
                <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'DEPARTMENT_OFFICER', 'ANALYST', 'CITIZEN']}>
                  <Layout>
                    <CitizenPortalPage />
                  </Layout>
                </ProtectedRoute>
              }
            />
            <Route
              path="/grievances"
              element={
                <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'ANALYST', 'CITIZEN']}>
                  <Layout>
                    <GrievancesPage />
                  </Layout>
                </ProtectedRoute>
              }
            />
            <Route
              path="/contacts"
              element={
                <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'ANALYST']}>
                  <Layout>
                    <ContactsPage />
                  </Layout>
                </ProtectedRoute>
              }
            />
            <Route
              path="/campaigns"
              element={
                <ProtectedRoute roles={['ADMIN', 'OPERATOR']}>
                  <Layout>
                    <CampaignsPage />
                  </Layout>
                </ProtectedRoute>
              }
            />
            <Route
              path="/analytics"
              element={
                <ProtectedRoute roles={['ADMIN', 'OPERATOR', 'ANALYST']}>
                  <Layout>
                    <AnalyticsPage />
                  </Layout>
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin"
              element={
                <ProtectedRoute roles={['ADMIN']}>
                  <Layout>
                    <AdminPage />
                  </Layout>
                </ProtectedRoute>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}

export default App;
