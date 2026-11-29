import createClient from "openapi-fetch";

import type { components, paths } from "@/api/schema";
import { toApiError } from "@/lib/household";

export type AccessToken = components["schemas"]["AccessTokenOut"];
export type CreatedAccessToken = components["schemas"]["AccessTokenCreatedOut"];

/** The longest a token lives and the default, in days (ADR-0027 section 3). */
export const DEFAULT_DAYS = 90;
export const MAX_DAYS = 365;

export const TOKENS_KEY = ["access-tokens"] as const;

const client = createClient<paths>({
  baseUrl: window.location.origin,
  credentials: "same-origin",
  fetch: (request) => globalThis.fetch(request),
});

export async function fetchTokens(): Promise<AccessToken[]> {
  const { data, error, response } = await client.GET("/api/access-tokens");
  if (!data) throw toApiError(error, response.status);
  return data;
}

/** The token comes back in this response only: it is never stored or shown again. */
export async function createToken(label: string, days: number): Promise<CreatedAccessToken> {
  const { data, error, response } = await client.POST("/api/access-tokens", { body: { label, days } });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export async function revokeToken(id: number): Promise<AccessToken> {
  const { data, error, response } = await client.POST("/api/access-tokens/{token_id}/revoke", {
    params: { path: { token_id: id } },
  });
  if (!data) throw toApiError(error, response.status);
  return data;
}

export const STATUS: Record<string, { label: string; variant: "ok" | "stale" | "closed" }> = {
  active: { label: "Active", variant: "ok" },
  expired: { label: "Expired", variant: "stale" },
  revoked: { label: "Revoked", variant: "closed" },
};

/** "30 Nov 2026" in an IANA zone (the Household's). */
export function formatDay(iso: string, timeZone: string): string {
  return new Intl.DateTimeFormat("en-AU", { timeZone, dateStyle: "medium" }).format(new Date(iso));
}

/** "30 Nov 2026, 9:05 am" in an IANA zone (the Household's). */
export function formatWhen(iso: string, timeZone: string): string {
  return new Intl.DateTimeFormat("en-AU", { timeZone, dateStyle: "medium", timeStyle: "short" }).format(
    new Date(iso),
  );
}
