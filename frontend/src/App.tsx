import React, { Suspense, lazy } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/layout/AppShell'
import { ProtectedRoute } from './components/layout/ProtectedRoute'
import { PageSkeleton } from './components/ui/Primitives'

// 5 Authentication screens (separate from the 12 main dashboard pages)
const LoginPage = lazy(() => import('./pages/auth/LoginPage'))
const RegisterPage = lazy(() => import('./pages/auth/RegisterPage'))
const ForgotPasswordPage = lazy(() => import('./pages/auth/ForgotPasswordPage'))
const ResetPasswordPage = lazy(() => import('./pages/auth/ResetPasswordPage'))
const UnauthorizedPage = lazy(() => import('./pages/auth/UnauthorizedPage'))

// EXACTLY 12 Main Dashboard Pages (lazy-loaded for fast initial paint & navigation)
const OverviewPage = lazy(() => import('./pages/OverviewPage'))
const DataSourcesPage = lazy(() => import('./pages/DataSourcesPage'))
const MonitoringPage = lazy(() => import('./pages/MonitoringPage'))
const IncidentsPage = lazy(() => import('./pages/IncidentsPage'))
const InvestigationPage = lazy(() => import('./pages/InvestigationPage'))
const EvidenceGraphPage = lazy(() => import('./pages/EvidenceGraphPage'))
const RemediationPage = lazy(() => import('./pages/RemediationPage'))
const ApprovalCenterPage = lazy(() => import('./pages/ApprovalCenterPage'))
const MLTrainingCenterPage = lazy(() => import('./pages/MLTrainingCenterPage'))
const AgentRunsPage = lazy(() => import('./pages/AgentRunsPage'))
const AuditReportsPage = lazy(() => import('./pages/AuditReportsPage'))
const SettingsPage = lazy(() => import('./pages/SettingsPage'))

export default function App() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-canvas p-8">
          <PageSkeleton />
        </div>
      }
    >
      <Routes>
        {/* Auth Screens */}
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/unauthorized" element={<UnauthorizedPage />} />

        {/* Protected 12-Page Workspace */}
        <Route
          path="/"
          element={
            <ProtectedRoute>
              <AppShell />
            </ProtectedRoute>
          }
        >
          <Route index element={<OverviewPage />} />
          <Route path="data-sources" element={<DataSourcesPage />} />
          <Route path="monitoring" element={<MonitoringPage />} />
          <Route path="incidents" element={<IncidentsPage />} />
          <Route path="investigation" element={<InvestigationPage />} />
          <Route path="evidence-graph" element={<EvidenceGraphPage />} />
          <Route path="remediation" element={<RemediationPage />} />
          <Route path="approvals" element={<ApprovalCenterPage />} />
          <Route path="ml-training" element={<MLTrainingCenterPage />} />
          <Route path="agent-runs" element={<AgentRunsPage />} />
          <Route path="audit-reports" element={<AuditReportsPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}
