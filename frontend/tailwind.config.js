/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        canvas: '#F4F6F9',
        surface: '#FFFFFF',
        lavender: {
          50: '#F7F9FC',
          100: '#EDF1F7',
          200: '#DCE3EE',
          300: '#C4CEDE',
        },
        brand: {
          50: '#EFF6FF',
          100: '#DBEAFE',
          200: '#BFDBFE',
          400: '#2563EB',
          500: '#0F5CA8',
          600: '#0C4A8A',
          700: '#09396B',
          800: '#072A50',
        },
        navy: {
          900: '#0F1B2D',
          800: '#16253B',
          700: '#243652',
          500: '#4A5B75',
          400: '#64748B',
          300: '#94A3B8',
        },
        sidebar: {
          bg: '#111C2D',
          hover: '#192840',
          active: '#1D304C',
          border: '#1E2E45',
          text: '#C6D2E3',
          muted: '#7B90AC',
          accent: '#38BDF8',
        },
      },
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'sans-serif'],
        mono: ['IBM Plex Mono', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      boxShadow: {
        card: '0 1px 2px rgba(15, 27, 45, 0.05)',
        cardHover: '0 3px 8px rgba(15, 27, 45, 0.08)',
        soft: '0 1px 3px rgba(15, 27, 45, 0.06)',
      },
      borderRadius: {
        xl2: '0.75rem',
      },
    },
  },
  plugins: [],
}
