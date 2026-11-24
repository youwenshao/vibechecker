import { getRequestConfig } from "next-intl/server";
import { localeOf, messages } from "../lib/locales.ts";

export default getRequestConfig(async ({ requestLocale }) => {
  const locale = localeOf(await requestLocale);
  return { locale, messages: await messages(locale), timeZone: "Asia/Hong_Kong" };
});
