import React from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../../lib/auth'
import type { UserProfile } from '../../types'
import { PageSkeleton } from '../ui/Primitives'

export function ProtectedRoute({
  children,
  roles,
}: {
  children: React.ReactNode
  roles?: Array<UserProfile['role']>
}) {
  const { user, loading, hasRole } = useAuth()
  const location = useLocation()

  if (loading) {
    return (
      <div className="min-h-screen bg-canvas p-10">
        <PageSkeleton />
      </div>
    )
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  }

  if (roles && roles.length > 0 && !hasRole(...roles)) {
    return <Navigate to="/unauthorized" replace />
  }

  return <>{children}</>
}
