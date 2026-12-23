/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        mesh: {
          ink: '#0f172a',
          teal: '#0f766e',
          'teal-dark': '#115e59',
          paper: '#f8fafc',
        },
      },
    },
  },
  plugins: [],
};
