/** @type {import('tailwindcss').Config} */
export default {
  // `dark:` follows a class, not the system setting: the page that offers a light mode (the knowledge base) puts it. The rest of the app has no dark: styles.
  darkMode: "class",
  content: ["./src/**/*.{ts,tsx}"],
  theme: { extend: { colors: { brand: { 400: "#67e8f9", 500: "#22d3ee", 600: "#0891b2" } } } },
  plugins: [],
};
