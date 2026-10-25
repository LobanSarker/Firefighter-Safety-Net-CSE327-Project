// Tailwind build settings. The colours and fonts must match partials/theme_head.html.
// Build (from the Web folder):  npx tailwindcss@3.4.16 -c tailwind/tailwind.config.js -i tailwind/input.css -o dashboards/static/dashboards/css/tailwind.css --minify
const c = (name) => `rgb(var(--${name}) / <alpha-value>)`;

module.exports = {
  darkMode: "class",
  content: [
    "./dashboards/templates/**/*.html",
    "./dashboards/static/dashboards/js/**/*.js",
  ],
  theme: {
    extend: {
      colors: {
        ink: c("ink"), muted: c("muted"), line: c("line"), cream: c("cream"), page: c("cream"),
        card: c("card"), soft: c("soft"), side: c("side"), night: c("side"),
        fire: c("fire"), teal: c("teal"), navy: c("navy"), amber: c("amber"),
      },
      fontFamily: { sans: ["Inter", "Segoe UI", "Nirmala UI", "Noto Sans Bengali", "system-ui", "sans-serif"] },
    },
  },
};
