# 0008 Web-Grundausstattung und Lint

Datum: 28.11.2026 · Status: angenommen · Meilenstein 1

**Kontext:** Fest stehen React 19.3, TypeScript 7 und Vite 8.4. TypeScript 7 hat keine Compiler-API; typescript-eslint verlangt TypeScript unter 6.1.

**Entscheidung:** React Router 8 (Data-Mode), TanStack Query 5, Tailwind CSS 4, eigene schlanke Komponenten. Lint mit oxlint und oxlint-tsgolint (typbewusst, wie im Vite-Template). Node 26 LTS im Container, npm mit `--ignore-scripts`.

**Alternativen:** shadcn/ui oder Mantine schon jetzt; ESLint mit TS-6-Alias; Biome; Node 24.

**Folgen:** Die Wahl eines UI-Baukastens fällt mit den ersten echten Ansichten (Freigabe-Queue). Nur eine TypeScript-Version im Projekt.
