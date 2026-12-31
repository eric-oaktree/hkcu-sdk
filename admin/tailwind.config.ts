import type { Config } from "tailwindcss";
import typography from "@tailwindcss/typography";

const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Catppuccin Mocha palette
        base: "#1e1e2e",
        mantle: "#181825",
        crust: "#11111b",
        surface0: "#313244",
        surface1: "#45475a",
        surface2: "#585b70",
        overlay0: "#6c7086",
        overlay1: "#7f849c",
        text: "#cdd6f4",
        subtext0: "#a6adc8",
        subtext1: "#bac2de",
        lavender: "#b4befe",
        blue: "#89b4fa",
        sapphire: "#74c7ec",
        sky: "#89dceb",
        teal: "#94e2d5",
        green: "#a6e3a1",
        yellow: "#f9e2af",
        peach: "#fab387",
        maroon: "#eba0ac",
        red: "#f38ba8",
        mauve: "#cba6f7",
        pink: "#f5c2e7",
        flamingo: "#f2cdcd",
        rosewater: "#f5e0dc",
      },
      typography: {
        mocha: {
          css: {
            "--tw-prose-body": "#cdd6f4",
            "--tw-prose-headings": "#cdd6f4",
            "--tw-prose-lead": "#a6adc8",
            "--tw-prose-links": "#cba6f7",
            "--tw-prose-bold": "#cdd6f4",
            "--tw-prose-counters": "#a6adc8",
            "--tw-prose-bullets": "#585b70",
            "--tw-prose-hr": "#313244",
            "--tw-prose-quotes": "#bac2de",
            "--tw-prose-quote-borders": "#45475a",
            "--tw-prose-captions": "#a6adc8",
            "--tw-prose-code": "#cba6f7",
            "--tw-prose-pre-code": "#cdd6f4",
            "--tw-prose-pre-bg": "#181825",
            "--tw-prose-th-borders": "#45475a",
            "--tw-prose-td-borders": "#313244",
            "table": {
              "font-size": "0.875rem",
            },
            "th": {
              "background-color": "#181825",
              "padding": "0.5rem 0.75rem",
            },
            "td": {
              "padding": "0.5rem 0.75rem",
            },
            "tr:nth-child(even)": {
              "background-color": "#181825",
            },
            "a": {
              "text-decoration": "none",
              "&:hover": {
                "text-decoration": "underline",
              },
            },
            "code::before": { content: '""' },
            "code::after": { content: '""' },
            "code": {
              "background-color": "#313244",
              "padding": "0.15rem 0.35rem",
              "border-radius": "0.25rem",
              "font-size": "0.85em",
            },
          },
        },
      },
    },
  },
  plugins: [typography],
};

export default config;
