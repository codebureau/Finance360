import type { ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { FiguresDisclosure } from "@/components/figures-disclosure";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Money } from "@/components/ui/money";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Reading, ReadingCheck, ReadingTable } from "@/lib/documents";
import {
  columnName,
  fieldName,
  groupName,
  NOT_FOUND_TEXT,
  residualText,
  STATUS,
  type ProfileDetail,
  type ProfileSummary,
} from "@/lib/document-profiles";

export function StatusBadge({ status }: { status: string }) {
  const s = STATUS[status] ?? { label: status, variant: "info" as const };
  return <Badge variant={s.variant}>{s.label}</Badge>;
}

export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm break-words">{children}</dd>
    </div>
  );
}

/** What a profile fills and checks: its fields (with labels) and the sums that must agree. */
export function ProfileDefinition({ profile }: { profile: ProfileDetail }) {
  const name = (key: string) => fieldName(profile.target, key);
  return (
    <>
      <Card>
        <CardHeader>
          <CardTitle>Fields it fills</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <p className="text-sm text-muted-foreground">
            A document is claimed when it contains every one of: {profile.claim.map((c) => `"${c}"`).join(", ")}.
          </p>
          <Table aria-label="Fields it fills">
            <TableHeader>
              <TableRow>
                <TableHead>Field</TableHead>
                <TableHead>Looks for</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {profile.fields.map((f) => (
                <TableRow key={f.key}>
                  <TableCell className="align-top">
                    {name(f.key)}
                    {f.required && <span className="ml-1 text-xs text-muted-foreground">(required)</span>}
                  </TableCell>
                  <TableCell className="text-muted-foreground">{f.labels.join(" / ")}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
      {profile.tables.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Tables it reads</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <p className="text-sm text-muted-foreground">
              A table is found by its header line, then read one row per line beneath it, each cell by its column.
            </p>
            <ul aria-label="Tables it reads" className="flex flex-col gap-2 text-sm">
              {profile.tables.map((t) => (
                <li key={t.key}>
                  <span className="font-medium">{groupName(t.key)}</span>
                  {t.required && <span className="text-muted-foreground"> (required)</span>}: header with{" "}
                  {t.columns.map((c) => (c.skip ? `${c.header.join(" / ")} (not read)` : `${columnName(c.key)} (${c.header.join(" / ")})`)).join(", ")}
                  {t.end.length > 0 && <>; ends at {t.end.map((e) => `"${e}"`).join(", ")}</>}.
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader>
          <CardTitle>Checks</CardTitle>
        </CardHeader>
        <CardContent>
          {profile.sums.length === 0 ? (
            <p className="text-sm text-muted-foreground">No sums to check.</p>
          ) : (
            <ul aria-label="Checks" className="flex flex-col gap-1 text-sm">
              {profile.sums.map((s) => (
                <li key={s.total}>
                  {name(s.total)} must equal {s.plus.map(name).join(" + ")}
                  {s.minus.length > 0 && ` − ${s.minus.map(name).join(" − ")}`}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </>
  );
}

/** The profile's JSON, read-only, collapsed until asked for. */
export function JsonView({ json }: { json: string }) {
  return (
    <details className="rounded-md border p-3">
      <summary className="cursor-pointer text-sm font-medium">Show the JSON</summary>
      <pre
        aria-label="Profile JSON"
        className="mt-3 max-h-96 overflow-auto rounded-md border border-border bg-muted p-3 font-mono text-xs break-words whitespace-pre-wrap"
      >
        {json}
      </pre>
    </details>
  );
}

const CHECK_BADGE = { agree: "ok", disagree: "flagged", skipped: "closed" } as const;

/**
 * What a profile found in the document, live: the figures with their page, the figures it did not
 * find, and each check. A Reading is never stored; these values are on screen only.
 */
export function ReadingView({ reading, target }: { reading: Reading; target: string }) {
  const name = (key: string) => fieldName(target, key);
  return (
    <div className="flex flex-col gap-3" data-testid="reading">
      <p className="flex items-center gap-2 text-sm">
        <Badge variant={reading.outcome === "ok" ? "ok" : reading.outcome === "warnings" ? "flagged" : "closed"}>
          {OUTCOME_TEXT[reading.outcome] ?? reading.outcome}
        </Badge>
        {OUTCOME_HELP[reading.outcome]}
      </p>
      {reading.found.length > 0 && (
        <Table aria-label="Found in the document">
          <TableHeader>
            <TableRow>
              <TableHead>Field</TableHead>
              <TableHead className="text-right">Found</TableHead>
              <TableHead className="w-16 text-right">Page</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {reading.found.map((f) => (
              <TableRow key={f.key}>
                <TableCell>{name(f.key)}</TableCell>
                <TableCell className="text-right">
                  {f.kind === "money" ? (
                    <Money amount={f.value} />
                  ) : f.kind === "fy" ? (
                    `Year ending ${f.value}`
                  ) : (
                    f.value
                  )}
                  {f.how === "absent" && <span className="ml-1 text-xs text-muted-foreground">(not stated: 0)</span>}
                </TableCell>
                <TableCell className="text-right text-muted-foreground">{f.page > 0 ? f.page : "—"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      {reading.not_found.length > 0 && (
        <ul aria-label="Not found" className="flex flex-col gap-1 text-sm">
          {reading.not_found.map((n) => (
            <li key={n.key}>
              <span className="font-medium">{name(n.key)}</span>
              {n.required && <span className="text-muted-foreground"> (required)</span>} not found:{" "}
              {NOT_FOUND_TEXT[n.reason] ?? n.reason}.
            </li>
          ))}
        </ul>
      )}
      {reading.tables.map((t) => (
        <TableView key={t.key} table={t} />
      ))}
      {reading.checks.length > 0 && (
        <ul aria-label="Check results" className="flex flex-col gap-1 text-sm">
          {reading.checks.map((c, i) => (
            <li key={`${c.kind}-${i}`} className="flex flex-wrap items-center gap-2">
              <Badge variant={CHECK_BADGE[c.status as keyof typeof CHECK_BADGE] ?? "info"}>
                {c.status === "agree" ? "Agrees" : c.status === "disagree" ? "Disagrees" : "Not checked"}
              </Badge>
              {c.message}
              <Residual check={c} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A row check's difference, on its own line: reported when nonzero, never folded into a row. */
function Residual({ check }: { check: ReadingCheck }) {
  if (check.residual == null || check.tolerance == null || check.residual === 0) return null;
  const show = (n: number) =>
    check.unit === "ppm" ? residualText(n, check.unit) : <Money amount={residualText(n, check.unit)} />;
  return (
    <span className="text-muted-foreground">
      Difference {show(check.residual)}, allowed {show(check.tolerance)}.
    </span>
  );
}

/** How one table read: the count headline first, the rows one disclosure away. */
function TableView({ table }: { table: ReadingTable }) {
  const title = groupName(table.key);
  if (table.status !== "read") {
    return (
      <p className="text-sm" data-testid={`table-${table.key}`}>
        <span className="font-medium">{title}</span>
        {table.required && <span className="text-muted-foreground"> (required)</span>} not found:{" "}
        {NOT_FOUND_TEXT[table.reason ?? ""] ?? table.reason}.
      </p>
    );
  }
  const partial = table.rows.filter((r) => r.partial).length;
  const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;
  const headline = [
    `${title}: ${plural(table.rows.length, "row", "rows")} read`,
    partial > 0 ? `${plural(partial, "row", "rows")} with a cell not read` : null,
    table.skipped_lines > 0 ? `${plural(table.skipped_lines, "other line", "other lines")} skipped` : null,
  ]
    .filter(Boolean)
    .join(", ");
  const keys = table.rows[0]?.cells.map((c) => c.key) ?? [];
  return (
    <div className="flex flex-col gap-2" data-testid={`table-${table.key}`}>
      <p className="text-sm font-medium">{headline}.</p>
      {table.crosses_page && (
        <p role="status" className="text-sm text-warning">
          The table continues on the next page. Only the rows on its first page were read, and its check was not run.
        </p>
      )}
      <FiguresDisclosure label="rows" name={title}>
        <Table aria-label={`Rows of ${title}`} className="text-xs [&_td]:px-1.5 [&_th]:px-1.5">
          <TableHeader>
            <TableRow>
              {keys.map((k) => (
                <TableHead key={k}>{columnName(k)}</TableHead>
              ))}
              <TableHead className="w-10 text-right">Pg</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {table.rows.map((row) => (
              <TableRow key={row.index}>
                {row.cells.map((c) => (
                  <TableCell key={c.key} className={c.kind && c.kind !== "text" ? "text-right" : undefined}>
                    {c.found ? (
                      c.kind === "money" ? (
                        <Money amount={c.value} />
                      ) : c.kind === "percent" ? (
                        `${c.value}%`
                      ) : c.kind === "text" && c.value !== c.text ? (
                        `${c.text} → ${c.value}`
                      ) : (
                        c.value
                      )
                    ) : (
                      <span className="text-muted-foreground">
                        {c.text || "—"}{" "}
                        <span className="text-xs">(not read: {NOT_FOUND_TEXT[c.reason ?? ""] ?? c.reason})</span>
                      </span>
                    )}
                  </TableCell>
                ))}
                <TableCell className="text-right text-muted-foreground">{row.page}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </FiguresDisclosure>
    </div>
  );
}

const OUTCOME_TEXT: Record<string, string> = {
  ok: "Reads",
  warnings: "Reads, with warnings",
  needs_repair: "Needs repair",
  unrecognised: "Not recognised",
};

const OUTCOME_HELP: Record<string, string> = {
  ok: "Every figure was found and every check agrees.",
  warnings: "Every required figure was found; a check disagrees or an optional figure is missing.",
  needs_repair: "The document is claimed, but a required figure was not found.",
  unrecognised: "The document does not contain the phrases this profile claims it by.",
};

/** The one-line facts of a profile: its form, source and version. */
export function ProfileFacts({ profile }: { profile: ProfileSummary }) {
  return (
    <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <Fact label="Fills">{profile.target_title}</Fact>
      <Fact label="Version">{profile.version}</Fact>
      <Fact label="Key">
        <span className="font-mono text-xs">{profile.key}</span>
      </Fact>
      <Fact label="Status">
        <StatusBadge status={profile.status} />
      </Fact>
    </dl>
  );
}
