/** @type {import('next').NextConfig} */
// `next build` exports static files that the FastAPI backend serves on the same port (see README → Deploy).
// `next dev` keeps the /api proxy so the frontend can hot-reload against a separately running backend.
const backend = process.env.CVD_BACKEND_URL || "http://127.0.0.1:8000";
const isBuild = process.env.NODE_ENV === "production";
export default {
  reactStrictMode: false,
  ...(isBuild
    ? { output: "export" }
    : { async rewrites() { return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }]; } }),
};
