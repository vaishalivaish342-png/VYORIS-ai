import React from 'react'
import { AlertTriangle, Inbox, Loader2, RefreshCw, X } from 'lucide-react'
import { cn } from '../../lib/utils'

export function Card({
  className,
  children,
}: {
  className?: string
  children: React.ReactNode
}) {
  return (
    <div
      className={cn(
        'rounded-lg border border-[#E2E5EB] bg-white shadow-card',
        className,
      )}
    >
      {children}
    </div>
  )
}

export function CardHeader({
  title,
  subtitle,
  action,
  className,
}: {
  title: string
  subtitle?: string
  action?: React.ReactNode
  className?: string
}) {
  return (
    <div className={cn('flex flex-wrap items-center justify-between gap-3 border-b border-[#ECEEF2] px-5 py-3.5', className)}>
      <div>
        <h3 className="text-[13px] font-semibold tracking-[-0.01em] text-[#0F172A]">{title}</h3>
        {subtitle && <p className="mt-0.5 text-[12px] text-[#64748B]">{subtitle}</p>}
      </div>
      {action && <div className="flex items-center gap-2">{action}</div>}
    </div>
  )
}

export function Button({
  variant = 'primary',
  size = 'md',
  loading = false,
  className,
  children,
  disabled,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger' | 'success'
  size?: 'sm' | 'md'
  loading?: boolean
}) {
  const styles = {
    primary: 'bg-[#0F5CA8] text-white hover:bg-[#0C4A8A] border border-[#0F5CA8]',
    secondary: 'bg-white text-[#1E293B] border border-[#CBD5E1] hover:bg-[#F7F9FC]',
    ghost: 'bg-transparent text-[#475569] border border-transparent hover:bg-[#EDF1F7] hover:text-[#0F1B2D]',
    danger: 'bg-[#B91C1C] text-white border border-[#B91C1C] hover:bg-[#991B1B]',
    success: 'bg-[#0F766E] text-white border border-[#0F766E] hover:bg-[#115E59]',
  }
  const sizes = {
    sm: 'px-2.5 py-1.5 text-[12px] rounded-md',
    md: 'px-3.5 py-2 text-[13px] rounded-md',
  }
  return (
    <button
      disabled={disabled || loading}
      className={cn(
        'inline-flex items-center justify-center gap-1.5 font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-[#3730A3]/20 disabled:cursor-not-allowed disabled:opacity-50',
        styles[variant],
        sizes[size],
        className,
      )}
      {...props}
    >
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
      {children}
    </button>
  )
}

export function Badge({
  tone = 'neutral',
  className,
  children,
}: {
  tone?: 'brand' | 'success' | 'warning' | 'danger' | 'neutral' | 'info'
  className?: string
  children: React.ReactNode
}) {
  const tones = {
    brand: 'bg-[#EFF6FF] text-[#0C4A8A] border-[#BFDBFE]',
    success: 'bg-[#F0FDFA] text-[#115E59] border-[#99F6E4]',
    warning: 'bg-[#FFFBEB] text-[#92400E] border-[#FCD34D]/60',
    danger: 'bg-[#FEF2F2] text-[#991B1B] border-[#FECACA]',
    info: 'bg-[#F0F9FF] text-[#075985] border-[#BAE6FD]',
    neutral: 'bg-[#F1F5F9] text-[#475569] border-[#E2E8F0]',
  }
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap tabular-nums',
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}

export function StatusBadge({ status }: { status?: string | null }) {
  const s = (status || 'unknown').toLowerCase()
  let tone: 'brand' | 'success' | 'warning' | 'danger' | 'neutral' | 'info' = 'neutral'
  let dot = 'bg-[#94A3B8]'
  if (['healthy', 'valid', 'completed', 'trained', 'approved', 'active', 'resolved', 'available'].includes(s)) {
    tone = 'success'
    dot = 'bg-[#16A34A]'
  } else if (['critical', 'invalid', 'failed', 'error', 'rejected', 'unavailable', 'blocked'].includes(s)) {
    tone = 'danger'
    dot = 'bg-[#DC2626]'
  } else if (['high', 'warning', 'degraded', 'partial', 'pending', 'awaiting_approval', 'abstained', 'further_investigation_requested'].includes(s)) {
    tone = 'warning'
    dot = 'bg-[#D97706]'
  } else if (['investigating', 'diagnosed', 'running', 'leading', 'validated', 'detected'].includes(s)) {
    tone = 'brand'
    dot = 'bg-[#0F5CA8]'
  } else if (['medium', 'info', 'plausible', 'decision_recorded'].includes(s)) {
    tone = 'info'
    dot = 'bg-[#0284C7]'
  }

  return (
    <Badge tone={tone}>
      <span className={cn('h-1.5 w-1.5 rounded-full', dot)} />
      {s.replace(/[_-]+/g, ' ')}
    </Badge>
  )
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string
  description: string
  actions?: React.ReactNode
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4 border-b border-[#E2E5EB] pb-4">
      <div>
        <h2 className="text-[19px] font-semibold tracking-[-0.02em] text-[#0F172A]">{title}</h2>
        <p className="mt-1 text-[13px] text-[#64748B]">{description}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: string
  description: string
  action?: React.ReactNode
  icon?: React.ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-[#CBD1DC] bg-[#F8F9FB] px-6 py-11 text-center">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-md border border-[#E2E5EB] bg-white text-[#475569]">
        {icon || <Inbox className="h-5 w-5" />}
      </div>
      <h4 className="text-[13px] font-semibold text-[#0F172A]">{title}</h4>
      <p className="mt-1 max-w-md text-[12px] leading-relaxed text-[#64748B]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function ErrorBanner({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  return (
    <div className="mb-4 flex items-start justify-between gap-3 rounded-md border border-[#F5CDCD] bg-[#FEF2F2] px-3.5 py-2.5 text-[12px] text-[#7F1D1D]">
      <div className="flex items-start gap-2">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#DC2626]" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <button
          onClick={onRetry}
          className="inline-flex shrink-0 items-center gap-1 rounded border border-[#F5CDCD] bg-white px-2 py-0.5 text-[11px] font-medium text-[#991B1B] hover:bg-[#FEE2E2]"
        >
          <RefreshCw className="h-3 w-3" /> Retry
        </button>
      )}
    </div>
  )
}

export function PageSkeleton() {
  return (
    <div className="animate-pulse space-y-5">
      <div className="h-6 w-52 rounded bg-[#E2E5EB]/80" />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-24 rounded-lg border border-[#E2E5EB] bg-white" />
        ))}
      </div>
      <div className="h-64 rounded-lg border border-[#E2E5EB] bg-white" />
    </div>
  )
}

export function Tabs({
  tabs,
  active,
  onChange,
}: {
  tabs: Array<{ id: string; label: string; count?: number }>
  active: string
  onChange: (id: string) => void
}) {
  return (
    <div className="mb-5 flex flex-wrap gap-5 border-b border-[#E2E5EB]">
      {tabs.map((tab) => {
        const isActive = tab.id === active
        return (
          <button
            key={tab.id}
            onClick={() => onChange(tab.id)}
            className={cn(
              '-mb-px inline-flex items-center gap-1.5 border-b-2 px-0.5 pb-2.5 text-[13px] font-medium transition-colors',
              isActive
                ? 'border-[#0F5CA8] text-[#0F5CA8]'
                : 'border-transparent text-[#64748B] hover:border-[#CBD5E1] hover:text-[#0F1B2D]',
            )}
          >
            {tab.label}
            {typeof tab.count === 'number' && (
              <span
                className={cn(
                  'rounded px-1.5 py-0.5 text-[10px] font-semibold tabular-nums',
                  isActive ? 'bg-[#0F5CA8] text-white' : 'bg-[#EDF1F7] text-[#475569]',
                )}
              >
                {tab.count}
              </span>
            )}
          </button>
        )
      })}
    </div>
  )
}

export function Modal({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean
  title: string
  onClose: () => void
  children: React.ReactNode
}) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#0F172A]/45 p-4">
      <div className="w-full max-w-xl rounded-lg border border-[#D4D9E2] bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-[#ECEEF2] px-5 py-3.5">
          <h3 className="text-[14px] font-semibold text-[#0F172A]">{title}</h3>
          <button
            onClick={onClose}
            className="rounded p-1 text-[#64748B] hover:bg-[#F1F3F6] hover:text-[#0F172A]"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="max-h-[75vh] overflow-y-auto px-5 py-4">{children}</div>
      </div>
    </div>
  )
}
