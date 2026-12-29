import type { Metadata } from 'next';
import { ThemeProvider } from 'next-themes';

import { Providers } from './providers';

import './globals.css';

export const metadata: Metadata = {
  title: 'Trovell',
  description: 'Developer dashboard for the Trovell RAG infrastructure.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    // `suppressHydrationWarning` because the theme class is written to
    // <html> before hydration — without it React warns about a
    // mismatch it caused itself.
    <html lang="en" suppressHydrationWarning>
      <body>
        <ThemeProvider
          attribute="class"
          defaultTheme="system"
          enableSystem
          disableTransitionOnChange
        >
          <Providers>{children}</Providers>
        </ThemeProvider>
      </body>
    </html>
  );
}
