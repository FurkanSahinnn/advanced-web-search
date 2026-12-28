import js from "@eslint/js";
import globals from "globals";
import jsxA11y from "eslint-plugin-jsx-a11y";
import reactHooks from "eslint-plugin-react-hooks";
import { defineConfig, globalIgnores } from "eslint/config";
import tseslint from "typescript-eslint";

export default defineConfig([
  globalIgnores(["dist/", "e2e/.output/"]),
  js.configs.recommended,
  tseslint.configs.recommended,
  {
    files: ["src/**/*.{ts,tsx}"],
    extends: [jsxA11y.flatConfigs.recommended],
    plugins: { "react-hooks": reactHooks },
    languageOptions: { globals: globals.browser },
    rules: {
      // The plugin's other rules prepare code for the React Compiler, which
      // this project does not use.
      "react-hooks/rules-of-hooks": "error",
      "react-hooks/exhaustive-deps": "error",
      // Our own inputs focus on purpose: the page's main field, or a field
      // that appears because the user asked for it.
      "jsx-a11y/no-autofocus": ["error", { ignoreNonDOM: true }],
      // Labels wrap a control next to a title and a hint.
      "jsx-a11y/label-has-associated-control": [
        "error",
        { assert: "either", depth: 4 },
      ],
    },
  },
  {
    // The "save to collection" overlay is still a plain div. Remove this once
    // it is a real dialog.
    files: ["src/pages/RepoResults.tsx"],
    rules: {
      "jsx-a11y/click-events-have-key-events": "off",
      "jsx-a11y/no-static-element-interactions": "off",
    },
  },
  {
    // <dialog> handles the keyboard itself; the mouse handler is for its backdrop.
    files: ["src/components/ui/dialog.tsx"],
    rules: { "jsx-a11y/no-noninteractive-element-interactions": "off" },
  },
  {
    files: ["scripts/**", "e2e/**", "*.config.{js,ts}"],
    languageOptions: { globals: globals.node },
  },
]);
