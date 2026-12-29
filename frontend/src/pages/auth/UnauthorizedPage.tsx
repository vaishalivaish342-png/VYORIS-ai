import React from 'react'
import { Link } from 'react-router-dom'
import { ShieldBan } from 'lucide-react'
import { AuthLayout } from '../../components/layout/AuthLayout'
import { useAuth } from '../../lib/auth'

export default function UnauthorizedPage() {
  const { user } = useAuth()
  return (
    <AuthLayout
      title="Access denied"
      subtitle="Your role does not permit viewing this page."
    >
      <div className="space-y-4">
        <div className="flex items-start gap-3 rounded-md border border-[#F5CDCD] bg-[#FEF2F2] p-3.5 text-[12px] text-[#7F1D1D]">
          <ShieldBan className="mt-0.5 h-4 w-4 shrink-0 text-[#DC2626]" />
          <p>
            {user
              ? `Signed in as ${user.email} (${user.role}). Request elevated permissions from your workspace administrator.`
              : 'Sign in with an authorized account to continue.'}
          </p>
        </div>
        <div className="flex gap-2.5">
          <Link
            to="/"
            className="flex-1 rounded-md bg-[#0F172A] px-4 py-2 text-center text-[13px] font-medium text-white hover:bg-[#1E293B]"
          >
            Overview
          </Link>
          <Link
            to="/login"
            className="flex-1 rounded-md border border-[#D4D9E2] bg-white px-4 py-2 text-center text-[13px] font-medium text-[#1E293B] hover:bg-[#F8F9FB]"
          >
            Switch account
          </Link>
        </div>
      </div>
    </AuthLayout>
  )
}
