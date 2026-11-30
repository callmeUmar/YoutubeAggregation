/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Backend origin, e.g. `http://localhost:8000`. When unset, the app uses the DEMO DATA mock. */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
