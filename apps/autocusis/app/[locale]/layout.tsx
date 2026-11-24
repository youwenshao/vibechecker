import "../globals.css";
import type { ReactNode } from "react";
import { notFound } from "next/navigation";
import { NextIntlClientProvider } from "next-intl";
import { locales, messages } from "../../lib/locales.ts";

type Params = Promise<{ locale: string }>;
export function generateStaticParams() {
  return locales.options.map((locale) => ({ locale }));
}
export async function generateMetadata({ params }: { params: Params }) {
  const parsed = locales.safeParse((await params).locale);
  if (!parsed.success) notFound();
  const copy = await messages(parsed.data);
  return { title: `${copy.title} · AutoCUSIS`, description: copy.description };
}
export default async function Layout({
  children,
  params,
}: {
  children: ReactNode;
  params: Params;
}) {
  const parsed = locales.safeParse((await params).locale);
  if (!parsed.success) notFound();
  return (
    <html lang={parsed.data}>
      <body>
        <NextIntlClientProvider
          locale={parsed.data}
          messages={await messages(parsed.data)}
          timeZone="Asia/Hong_Kong"
        >
          {children}
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
