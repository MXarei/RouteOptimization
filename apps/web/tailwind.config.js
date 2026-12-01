/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Vazirmatn", "Segoe UI", "Tahoma", "sans-serif"],
      },
      colors: {
        ink: {
          950: "#0b1220",
          900: "#111827",
          800: "#1e293b",
        },
        accent: {
          DEFAULT: "#0d9488",
          soft: "#14b8a6",
        },
      },
    },
  },
  plugins: [],
};
