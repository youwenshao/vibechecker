export type CatalogPin = {
  sha: string;
  sources: readonly { directory: string; exclude?: readonly string[] }[];
};

export const catalogPin: CatalogPin = {
  sha: "7bb3f42aa0b0f050848fc9690d1f97ae03df401f",
  sources: [
    { directory: "2026-27" },
    // The source's 2025-26 folder and this one catalog-only subject are schema v1.
    { directory: "no-terms", exclude: ["LSED"] },
  ],
};
