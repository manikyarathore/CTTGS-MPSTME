import colors from "tailwindcss/colors";

/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#12181f",
        // keep Tailwind's slate-50..900 shades; plain `text-slate` = #3c4753
        slate: { ...colors.slate, DEFAULT: "#3c4753" },
        accent: "#2f6f4e"
      }
    }
  },
  plugins: []
};
