// ESLint 9 flat config: Next.js core-web-vitals + TypeScript rules (eslint-config-next).
import next from "eslint-config-next/core-web-vitals";
import ts from "eslint-config-next/typescript";

export default [
  { ignores: [".next/**", "node_modules/**", "next-env.d.ts", "scripts/**"] },
  ...next,
  ...ts,
];
