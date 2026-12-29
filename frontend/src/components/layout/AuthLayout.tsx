import React from 'react'

function BrandMark({ dark = false }: { dark?: boolean }) {
  return (
    <div
      className={`flex h-8 w-8 items-center justify-center rounded-md border ${
        dark ? 'border-[#2563EB]/40 bg-[#0F5CA8] text-white' : 'border-[#0F5CA8] bg-[#0F5CA8] text-white'
      }`}
    >
      <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="6" cy="6" r="2.2" />
        <circle cx="18" cy="6" r="2.2" />
        <circle cx="12" cy="18" r="2.2" />
        <path d="M8.2 6h7.6M7.2 7.9l3.6 8.2M16.8 7.9l-3.6 8.2" />
      </svg>
    </div>
  )
}

export function AuthLayout({
  title,
  subtitle,
  children,
}: {
  title: string
  subtitle: string
  children: React.ReactNode
}) {
  return (
    <div className="min-h-screen bg-[#F6F7F9] flex flex-col lg:flex-row">
      {/* Architectural Slate Brand Column */}
      <div
        className="hidden lg:flex lg:w-[42%] flex-col justify-between bg-[#111C2D] p-12 text-white relative overflow-hidden"
        style={{
          backgroundImage:
            'linear-gradient(to right, rgba(148,163,184,0.05) 1px, transparent 1px), linear-gradient(to bottom, rgba(148,163,184,0.05) 1px, transparent 1px)',
          backgroundSize: '40px 40px',
        }}
      >
        <div className="relative z-10 flex items-center gap-3">
          <BrandMark dark />
          <div>
            <p className="text-[15px] font-bold tracking-[0.05em] text-white">VYORIS</p>
            <p className="text-[11px] text-[#94A3B8]">Incident Intelligence &amp; Decision Support</p>
          </div>
        </div>

        <div className="relative z-10 max-w-md">
          <p className="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-[#38BDF8]">
            Read-Only Operations Console
          </p>
          <h1 className="text-[28px] font-semibold leading-[1.22] tracking-[-0.025em] text-white">
            Trace incidents from raw signals to auditable remediation plans.
          </h1>
          <p className="mt-4 text-[13px] leading-[1.65] text-[#CBD5E1]">
            Structured ingestion, correlated detection, LangGraph investigation, and risk-rated
            human approvals operating strictly on verified workspace inputs.
          </p>

          <dl className="mt-9 grid grid-cols-1 gap-4 border-t border-white/10 pt-7 text-[12px]">
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-[#94A3B8]">Data policy</dt>
              <dd className="font-mono text-[#E2E8F0]">Input-driven · no synthetic records</dd>
            </div>
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-[#94A3B8]">Execution mode</dt>
              <dd className="font-mono text-[#86EFAC]">execution_allowed = false</dd>
            </div>
            <div className="flex items-baseline justify-between gap-4">
              <dt className="text-[#94A3B8]">Audit integrity</dt>
              <dd className="font-mono text-[#E2E8F0]">SHA-256 hash-chained log</dd>
            </div>
          </dl>
        </div>

        <div className="relative z-10 flex items-center justify-between border-t border-white/10 pt-5 text-[11px] text-[#64748B]">
          <span>IIT Madras / FedEx SMART Center</span>
          <span className="font-mono">v1.0.0</span>
        </div>
      </div>

      {/* Form Workspace */}
      <div className="flex flex-1 items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-[400px]">
          <div className="mb-6 flex items-center gap-2.5 lg:hidden">
            <BrandMark />
            <span className="text-[15px] font-bold tracking-[0.05em] text-[#0F1B2D]">VYORIS</span>
          </div>

          <div className="rounded-lg border border-[#E2E5EB] bg-white p-7 shadow-card">
            <h2 className="text-[19px] font-semibold tracking-[-0.02em] text-[#0F172A]">{title}</h2>
            <p className="mt-1 text-[13px] text-[#64748B]">{subtitle}</p>
            <div className="mt-6">{children}</div>
          </div>

          <p className="mt-5 text-center text-[11px] text-[#94A3B8]">
            Access is restricted to authorized workspace members.
          </p>
        </div>
      </div>
    </div>
  )
}
