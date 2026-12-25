'use client'

import { useState, useEffect } from 'react'
import { Logo } from '@/ui/layout/Logo'
import { LoginForm } from './components/LoginForm'
import { LanguageSwitch } from '@/ui/design-system/components/LanguageSwitch'
import { useT } from '@/lib/i18n'
import { Sun, Moon } from 'lucide-react'

export interface LoginPageProps {
  onLogin?: () => void
  dark?: boolean
  onToggleDark?: () => void
  children?: React.ReactNode
}

export default function LoginPage({ onLogin = () => {}, dark: controlledDark, onToggleDark, children }: LoginPageProps) {
  const { t, lang } = useT()
  const isRtl = lang === 'ar'

  // Internal theme fallback if not passed from parent
  const [internalDark, setInternalDark] = useState(false)
  useEffect(() => {
    if (typeof document !== 'undefined') {
      setInternalDark(document.body.classList.contains('dark-mode'))
    }
  }, [])

  const isDarkMode = controlledDark !== undefined ? controlledDark : internalDark

  const handleToggleTheme = () => {
    if (onToggleDark) {
      onToggleDark()
    } else {
      const next = !internalDark
      setInternalDark(next)
      if (typeof document !== 'undefined') {
        if (next) {
          document.body.classList.add('dark-mode')
        } else {
          document.body.classList.remove('dark-mode')
        }
      }
    }
  }

  return (
    <div className="login-root-viewport">
      {/* Background ambient lighting */}
      <div className="login-ambient-glow glow-top-left" />
      <div className="login-ambient-glow glow-bottom-right" />

      {/* Top action bar: Language and Theme switches */}
      <header className="login-top-bar">
        <div className="login-brand-mini">
          <Logo size={36} showText textColor="var(--heading-text)" />
        </div>
        <div className="login-top-controls">
          <button
            type="button"
            onClick={handleToggleTheme}
            className="login-theme-btn"
            title={isDarkMode ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
            aria-label="Toggle color theme"
          >
            {isDarkMode ? <Sun size={17} /> : <Moon size={17} />}
          </button>
          <LanguageSwitch />
        </div>
      </header>

      {/* Main split login card */}
      <main className="login-main-container">
        <div className="login-split-card">
          {/* Left Branded / Illustration Section */}
          <section className="login-visual-panel" aria-label="Brand Overview">
            <div className="visual-panel-content">
              {/* Brand Header */}
              <div className="visual-brand-header">
                <Logo size={48} showText textColor="#FFFFFF" />
                <h1 className="text-lg font-semibold text-white/95 mt-2">
                  {lang === 'ar'
                    ? 'نافيجين CRM — إدارة توزيع الأدوية'
                    : 'Navigen Pharmaceutical CRM'}
                </h1>
                <p className="visual-brand-tagline">
                  {lang === 'ar'
                    ? 'المنظومة المتكاملة للخدمات اللوجستية وتوزيع الأدوية'
                    : 'Intelligent Pharmaceutical Supply Chain & Commercial Distribution'}
                </p>
              </div>

              {/* Pharmaceutical Supply Chain SVG Illustration */}
              <div className="visual-illustration-wrap">
                <svg
                  viewBox="0 0 540 360"
                  fill="none"
                  xmlns="http://www.w3.org/2000/svg"
                  className="visual-svg-graphic"
                  aria-hidden="true"
                >
                  <defs>
                    <linearGradient id="hubGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                      <stop offset="0%" stopColor="#2563EB" stopOpacity="0.85" />
                      <stop offset="100%" stopColor="#0D9488" stopOpacity="0.7" />
                    </linearGradient>
                    <linearGradient id="vanGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                      <stop offset="0%" stopColor="#38BDF8" />
                      <stop offset="100%" stopColor="#2563EB" />
                    </linearGradient>
                    <radialGradient id="pulseGlow" cx="50%" cy="50%" r="50%">
                      <stop offset="0%" stopColor="#38BDF8" stopOpacity="0.4" />
                      <stop offset="100%" stopColor="#38BDF8" stopOpacity="0" />
                    </radialGradient>
                    <filter id="softShadow" x="-10%" y="-10%" width="120%" height="120%">
                      <feDropShadow dx="0" dy="8" stdDeviation="12" floodColor="#0F172A" floodOpacity="0.35" />
                    </filter>
                  </defs>

                  {/* Ambient grid & transit network tracks */}
                  <g opacity="0.35" stroke="#93C5FD" strokeWidth="1.2" strokeDasharray="4 6">
                    <line x1="60" y1="280" x2="480" y2="280" />
                    <line x1="120" y1="120" x2="420" y2="120" />
                    <path d="M 120 120 C 180 200, 240 220, 320 280" />
                    <path d="M 420 120 C 380 180, 280 220, 180 280" />
                  </g>

                  {/* Central Distribution Facility / Warehouse Silhouette */}
                  <g filter="url(#softShadow)">
                    <rect x="70" y="160" width="160" height="120" rx="10" fill="#1E293B" stroke="#334155" strokeWidth="1.5" />
                    <polygon points="70,160 150,110 230,160" fill="#0F172A" stroke="#334155" strokeWidth="1.5" />
                    {/* Warehouse bays */}
                    <rect x="90" y="210" width="34" height="70" rx="4" fill="#334155" />
                    <rect x="135" y="210" width="34" height="70" rx="4" fill="#334155" />
                    <rect x="180" y="210" width="34" height="70" rx="4" fill="#334155" />
                    {/* Medical Cross Sign on Hub */}
                    <circle cx="150" cy="145" r="14" fill="#10B981" />
                    <path d="M 147 137 H 153 V 153 H 147 Z M 142 142 H 158 V 148 H 142 Z" fill="#FFFFFF" />
                  </g>

                  {/* High-Tech Cold-Chain Transport Vehicle */}
                  <g filter="url(#softShadow)">
                    {/* Van Body */}
                    <rect x="290" y="195" width="165" height="80" rx="10" fill="url(#vanGrad)" />
                    {/* Cabin front */}
                    <path d="M 455 225 L 485 240 C 490 242 492 248 492 254 L 492 275 L 455 275 Z" fill="#1D4ED8" />
                    {/* Windshield */}
                    <path d="M 455 227 L 480 242 L 455 242 Z" fill="#BAE6FD" opacity="0.8" />
                    {/* Side cargo badge */}
                    <rect x="310" y="212" width="75" height="26" rx="6" fill="#FFFFFF" opacity="0.95" />
                    <text x="347" y="229" fill="#1E3A8A" fontSize="10" fontWeight="bold" textAnchor="middle" fontFamily="sans-serif">
                      NAVIGEN
                    </text>
                    {/* Wheels */}
                    <circle cx="330" cy="278" r="17" fill="#0F172A" stroke="#64748B" strokeWidth="3" />
                    <circle cx="330" cy="278" r="7" fill="#CBD5E1" />
                    <circle cx="445" cy="278" r="17" fill="#0F172A" stroke="#64748B" strokeWidth="3" />
                    <circle cx="445" cy="278" r="7" fill="#CBD5E1" />
                  </g>

                  {/* Connected GPS / IoT Telemetry Node Pulse */}
                  <circle cx="370" cy="140" r="32" fill="url(#pulseGlow)" />
                  <circle cx="370" cy="140" r="10" fill="#0EA5E9" stroke="#E0F2FE" strokeWidth="2.5" />
                  <path d="M 370 150 L 370 195" stroke="#38BDF8" strokeWidth="2" strokeDasharray="3 3" />
                </svg>
              </div>
            </div>

            {/* Organic Flow Wave Divider */}
            <div className={`organic-wave-divider ${isRtl ? 'rtl' : 'ltr'}`} aria-hidden="true">
              <svg viewBox="0 0 100 1000" preserveAspectRatio="none" className="wave-svg">
                <path
                  d="M0,0 C65,220 10,460 75,700 C110,830 35,930 65,1000 L100,1000 L100,0 Z"
                  fill="var(--login-form-surface)"
                />
              </svg>
            </div>
          </section>

          {/* Right Form Section */}
          <section className="login-form-panel" aria-label="Sign In Form">
            <div className="form-panel-inner">
              <div className="form-header-badge">
                <span>{lang === 'ar' ? 'بوابة الدخول الرسمية' : 'OFFICIAL ENTERPRISE ACCESS'}</span>
              </div>

              {/* Render custom auth content or embedded multi-screen LoginForm */}
              {children ?? <LoginForm onLogin={onLogin} embedded={true} />}

              {/* Security & compliance footer */}
              <footer className="form-security-footer">
                <p>
                  🔒 {lang === 'ar' ? 'تشفير آمن 256-بت' : '256-bit TLS Encrypted'} •{' '}
                  {lang === 'ar' ? 'نظام الصلاحيات المحمي' : 'Role-Based Access Control'} • Navigen Suite
                </p>
              </footer>
            </div>
          </section>
        </div>
      </main>

      <style jsx>{`
        .login-root-viewport {
          --login-form-surface: var(--surface, #ffffff);
          min-height: 100vh;
          width: 100%;
          display: flex;
          flex-direction: column;
          position: relative;
          background: var(--bg, #f4f7fb);
          color: var(--heading-text, #0f172a);
          overflow-x: hidden;
          padding: 16px 20px 32px;
          box-sizing: border-box;
          transition: background 0.25s ease, color 0.25s ease;
        }

        :global(.dark-mode) .login-root-viewport {
          --login-form-surface: var(--surface, #132238);
          background: #08101e;
        }

        /* Ambient Glow Spheres */
        .login-ambient-glow {
          position: absolute;
          border-radius: 50%;
          filter: blur(100px);
          pointer-events: none;
          z-index: 0;
          opacity: 0.45;
        }

        .glow-top-left {
          top: -120px;
          inset-inline-start: -100px;
          width: 480px;
          height: 480px;
          background: radial-gradient(circle, rgba(37, 99, 235, 0.25) 0%, rgba(37, 99, 235, 0) 70%);
        }

        .glow-bottom-right {
          bottom: -150px;
          inset-inline-end: -100px;
          width: 520px;
          height: 520px;
          background: radial-gradient(circle, rgba(16, 185, 129, 0.18) 0%, rgba(16, 185, 129, 0) 70%);
        }

        /* Top Bar */
        .login-top-bar {
          display: flex;
          justify-content: space-between;
          align-items: center;
          width: 100%;
          max-width: 1180px;
          margin: 0 auto 16px;
          z-index: 10;
        }

        .login-brand-mini {
          display: flex;
          align-items: center;
        }

        .login-top-controls {
          display: flex;
          align-items: center;
          gap: 12px;
        }

        .login-theme-btn {
          width: 38px;
          height: 38px;
          border-radius: 10px;
          background: var(--surface, #ffffff);
          border: 1px solid var(--border-soft, #e2e8f0);
          color: var(--heading-text, #0f172a);
          display: inline-flex;
          align-items: center;
          justify-content: center;
          cursor: pointer;
          transition: all 0.2s ease;
          box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
        }

        .login-theme-btn:hover {
          background: var(--surface-raised, #f1f5f9);
          transform: translateY(-1px);
        }

        /* Main Center Layout */
        .login-main-container {
          flex: 1;
          display: flex;
          align-items: center;
          justify-content: center;
          width: 100%;
          max-width: 1180px;
          margin: 0 auto;
          z-index: 1;
        }

        .login-split-card {
          width: 100%;
          display: grid;
          grid-template-columns: 1.05fr 1fr;
          border-radius: 28px;
          overflow: hidden;
          background: var(--login-form-surface);
          box-shadow: 0 24px 60px -12px rgba(15, 23, 42, 0.16), 0 8px 24px -8px rgba(15, 23, 42, 0.08);
          border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.07));
          min-height: 640px;
          position: relative;
        }

        :global(.dark-mode) .login-split-card {
          box-shadow: 0 24px 64px -12px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(255, 255, 255, 0.07);
          border: 1px solid rgba(255, 255, 255, 0.08);
        }

        /* Left Visual Section */
        .login-visual-panel {
          position: relative;
          background: linear-gradient(145deg, #0a192f 0%, #112948 50%, #17375e 100%);
          color: #ffffff;
          padding: 44px 48px;
          display: flex;
          flex-direction: column;
          justify-content: space-between;
          overflow: hidden;
        }

        .visual-panel-content {
          position: relative;
          z-index: 2;
          display: flex;
          flex-direction: column;
          height: 100%;
          justify-content: space-between;
        }

        .visual-brand-header {
          margin-bottom: 24px;
        }

        .visual-brand-tagline {
          color: #cbd5e1;
          font-size: 14px;
          line-height: 1.5;
          margin: 12px 0 0;
          max-width: 380px;
          font-weight: 400;
        }

        .visual-illustration-wrap {
          flex: 1;
          display: flex;
          align-items: center;
          justify-content: center;
          min-height: 240px;
          margin: 16px 0;
        }

        .visual-svg-graphic {
          width: 100%;
          max-width: 460px;
          height: auto;
          filter: drop-shadow(0 12px 24px rgba(0, 0, 0, 0.3));
        }

        /* Organic Wave Divider */
        .organic-wave-divider {
          position: absolute;
          top: 0;
          bottom: 0;
          inset-inline-end: -1px;
          width: 52px;
          height: 100%;
          z-index: 3;
          pointer-events: none;
        }

        .organic-wave-divider.rtl {
          transform: scaleX(-1);
        }

        .wave-svg {
          width: 100%;
          height: 100%;
          display: block;
        }

        /* Right Form Section */
        .login-form-panel {
          position: relative;
          background: var(--login-form-surface);
          display: flex;
          flex-direction: column;
          justify-content: center;
          padding: 44px 48px;
          z-index: 2;
        }

        .form-panel-inner {
          width: 100%;
          max-width: 440px;
          margin: 0 auto;
        }

        .form-header-badge {
          margin-bottom: 12px;
        }

        .form-header-badge span {
          display: inline-block;
          font-size: 10px;
          font-weight: 700;
          letter-spacing: 0.08em;
          color: var(--accent-primary, #2563eb);
          background: rgba(37, 99, 235, 0.09);
          padding: 3px 9px;
          border-radius: 6px;
        }

        .form-security-footer {
          margin-top: 24px;
          padding-top: 16px;
          border-top: 1px solid var(--border-soft, rgba(0, 0, 0, 0.07));
          text-align: center;
        }

        .form-security-footer p {
          font-size: 11px;
          color: var(--muted-text, #64748b);
          margin: 0;
          line-height: 1.4;
        }

        /* Responsive Breakpoints */
        @media (max-width: 960px) {
          .login-split-card {
            grid-template-columns: 1fr;
            min-height: auto;
          }

          .organic-wave-divider {
            display: none;
          }

          .login-visual-panel {
            padding: 28px 24px;
          }

          .visual-illustration-wrap {
            display: none;
          }

          .visual-brand-tagline {
            max-width: 100%;
          }

          .login-form-panel {
            padding: 32px 24px;
          }
        }

        @media (max-width: 600px) {
          .login-root-viewport {
            padding: 12px 10px 24px;
          }

          .login-split-card {
            border-radius: 18px;
          }

          .login-form-panel {
            padding: 24px 16px;
          }
        }
      `}</style>
    </div>
  )
}
