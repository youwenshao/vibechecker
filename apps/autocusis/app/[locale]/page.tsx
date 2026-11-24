import Planner from "../../components/planner.tsx";
import { localeOf } from "../../lib/locales.ts";

export const dynamic = "force-dynamic";

export default async function Page({ params }: { params: Promise<{ locale: string }> }) {
  const locale = localeOf((await params).locale);
  return <Planner locale={locale} siteKey={process.env.AUTOCUSIS_TURNSTILE_SITE_KEY ?? ""} />;
}
