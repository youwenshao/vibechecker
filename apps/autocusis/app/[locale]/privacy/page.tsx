import { localeOf, messages } from "../../../lib/locales.ts";

export default async function Privacy({ params }: { params: Promise<{ locale: string }> }) {
  const locale = localeOf((await params).locale);
  const t = await messages(locale);
  const alternate = locale === "en" ? "zh-HK" : "en";
  return (
    <div className="shell privacy-shell">
      <header className="topbar">
        <a className="wordmark" href={`/${locale}`}>
          <span className="brand-icon" aria-hidden="true">
            A
          </span>
          AutoCUSIS
        </a>
        <a className="plain-link" lang={alternate} href={`/${alternate}/privacy`}>
          {t.otherLanguage}
        </a>
      </header>
      <main className="privacy-page">
        <a className="plain-link" href={`/${locale}`}>
          {t.privacyBack}
        </a>
        <h1>{t.privacyTitle}</h1>
        <p className="intro-copy">{t.privacyIntro}</p>
        <section>
          <h2>{t.privacyAuthTitle}</h2>
          <p>{t.privacyAuth}</p>
        </section>
        <section>
          <h2>{t.privacyAITitle}</h2>
          <p>{t.privacyAI}</p>
          <p className="privacy-links">
            {t.privacyProviders}
            <br />
            <a
              href="https://cdn.deepseek.com/policies/zh-CN/deepseek-open-platform-privacy-policy.html"
              hrefLang="zh-CN"
            >
              {locale === "en" ? "Privacy policy" : "私隱政策"}
            </a>
            <a
              href="https://cdn.deepseek.com/policies/en-US/deepseek-open-platform-terms-of-service.html"
              hrefLang="en"
            >
              {locale === "en" ? "Terms" : "服務條款"}
            </a>
          </p>
        </section>
        <section>
          <h2>{t.privacyStoreTitle}</h2>
          <p>{t.privacyStore}</p>
        </section>
        <section>
          <h2>{t.privacyRightsTitle}</h2>
          <p>{t.privacyRights}</p>
        </section>
      </main>
    </div>
  );
}
