/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        cream: {
          50: '#fdfbf9',
          100: '#fbf9f5',
          200: '#f6f2ea',
          300: '#ede4d4',
        },
        terracotta: {
          50: '#fdf6f2',
          100: '#fdf2ea',
          200: '#fae0d1',
          500: '#c26d3d',
          600: '#a85b30',
          700: '#8e4925',
        },
        sage: {
          50: '#f2f8f4',
          100: '#edf7f0',
          500: '#2d7a4f',
          600: '#246340',
        },
        amber: {
          50: '#fffbeb',
          100: '#fef3c7',
          500: '#d97706',
          600: '#b45309',
        },
        crimson: {
          50: '#fef2f2',
          100: '#fee2e2',
          500: '#dc2626',
          600: '#b91c1c',
        },
        surface: '#ffffff',
        border: '#ebe4d8',
        'border-subtle': '#f0eae0',
        'text-main': '#2b2520',
        'text-muted': '#786f66',
        'text-soft': '#a3998f',
      },
      fontFamily: {
        sans: ['Plus Jakarta Sans', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      boxShadow: {
        card: '0 2px 8px rgba(0,0,0,0.02), 0 1px 2px rgba(0,0,0,0.03)',
        'card-hover': '0 6px 16px rgba(0,0,0,0.04), 0 2px 4px rgba(0,0,0,0.03)',
      }
    },
  },
  plugins: [],
}
