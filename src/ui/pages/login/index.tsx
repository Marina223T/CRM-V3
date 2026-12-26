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
            <img
              src="/login-navigator.jpg"
              alt={lang === 'ar' ? 'نافيجين Navigator' : 'Navigen Navigator'}
              className="visual-hero-image"
            />

            {/* Organic Flow Wave Divider */}
            <div className={`organic-wave-divider ${isRtl ? 'rtl' : 'ltr'}`} aria-hidden="true">
              <svg viewBox="0 0 100 1000" preserveAspectRatio="none" className="wave-svg">
                <path
                  d="M0,0 C55,280 20,620 68,1000 L100,1000 L100,0 Z"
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
          grid-template-columns: 48fr 52fr;
          border-radius: 28px;
          overflow: hidden;
          background: var(--login-form-surface);
          box-shadow: 0 24px 60px -12px rgba(15, 23, 42, 0.16), 0 8px 24px -8px rgba(15, 23, 42, 0.08);
          border: 1px solid var(--border-subtle, rgba(0, 0, 0, 0.07));
          min-height: 760px;
          position: relative;
        }

        :global(.dark-mode) .login-split-card {
          box-shadow: 0 24px 64px -12px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(255, 255, 255, 0.07);
          border: 1px solid rgba(255, 255, 255, 0.08);
        }

        /* Left Visual Section */
        .login-visual-panel {
          position: relative;
          background: #0a2042;
          color: #ffffff;
          padding: 0;
          min-height: 760px;
          height: 100%;
          overflow: hidden;
        }

        .visual-hero-image {
          position: absolute;
          inset: 0;
          width: 100%;
          height: 100%;
          object-fit: cover;
          object-position: left center;
          display: block;
        }

        /* Organic Wave Divider */
        .organic-wave-divider {
          position: absolute;
          top: 0;
          bottom: 0;
          inset-inline-end: -1px;
          width: 56px;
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
          padding: 52px 56px;
          z-index: 2;
        }

        .form-panel-inner {
          width: 100%;
          max-width: 460px;
          margin: 0 auto;
        }

        .form-header-badge {
          margin-bottom: 18px;
        }

        .form-header-badge span {
          display: inline-block;
          font-size: 11px;
          font-weight: 700;
          letter-spacing: 0.08em;
          color: var(--accent-primary, #2563eb);
          background: rgba(37, 99, 235, 0.09);
          padding: 5px 12px;
          border-radius: 7px;
        }

        /* Visual scale & spacing of embedded LoginForm */
        .form-panel-inner :global(.auth-tabs),
        .form-panel-inner :global([role='tablist']) {
          margin-bottom: 24px;
        }

        .form-panel-inner :global(h1),
        .form-panel-inner :global(h2) {
          font-size: 26px;
          line-height: 1.25;
          margin-bottom: 18px;
        }

        .form-panel-inner :global(.form-grid) {
          gap: 18px;
        }

        .form-panel-inner :global(input[type='email']),
        .form-panel-inner :global(input[type='password']),
        .form-panel-inner :global(input[type='text']) {
          height: 48px;
          font-size: 15px;
          border-radius: 12px;
        }

        .form-panel-inner :global(.full-button) {
          min-height: 48px;
          font-size: 15px;
          border-radius: 999px;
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
            min-height: 0;
            height: auto;
          }

          .visual-hero-image {
            position: relative;
            inset: auto;
            width: 100%;
            height: auto;
            max-height: 440px;
            object-fit: contain;
            object-position: center;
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
