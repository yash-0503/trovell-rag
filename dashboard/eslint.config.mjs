import next from 'eslint-config-next';

/**
 * The lint configuration.
 *
 * `eslint-config-next` ships a native flat config in Next 16, so
 * there is no `FlatCompat` wrapper — the compat path throws on a
 * circular plugin reference.
 */
const eslintConfig = [
  ...next,
  {
    ignores: [
      '.next/**',
      'out/**',
      'node_modules/**',
      'test-results/**',
      'playwright-report/**',
    ],
  },
];

export default eslintConfig;
