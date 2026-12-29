/**
 * The dashboard is built as a static export and shipped inside the
 * Python wheel, then served by FastAPI at /dashboard.
 *
 * That means: no server, no server actions, no route handlers, no
 * middleware, no rewrites. The export build rejects each of them, so
 * they are not here — the client talks to the FastAPI API directly,
 * same-origin, with the bearer token.
 */
const nextConfig = {
  output: 'export',

  // The app is served at /dashboard. `basePath` prefixes every asset
  // URL and every <Link>; the exported `out/` directory itself is NOT
  // prefixed, so the mount root has to equal this.
  basePath: '/dashboard',

  // false → out/overview.html + out/overview.txt
  // true  → out/overview/index.html + out/overview/index.txt
  //
  // false keeps one flat namespace, and the FastAPI resolver is then
  // a plain "try <path>.html" lookup.
  trailingSlash: false,

  // There is no image optimiser in a static export.
  images: { unoptimized: true },

  reactStrictMode: true,
  poweredByHeader: false,
};

export default nextConfig;
