import { TriangleAlert } from "lucide-react";

import { Fact, StatusBadge } from "@/components/document-profile-parts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Money } from "@/components/ui/money";
import { StatTile } from "@/components/stat-tile";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ViewCard } from "@/components/view-card";
import {
  BLOCKING_TEXT,
  ERROR_TEXT,
  KIND_TEXT,
  reportHeadline,
  SKIP_TEXT,
  sumOf,
  WARNING_TEXT,
  type ImportProfileDetail,
  type ImportProfileReport,
} from "@/lib/import-profiles";

export { Fact, StatusBadge };

const kindName = (kind: string) => KIND_TEXT[kind] ?? kind;

/**
 * What a profile read from its file, live: a plain sentence first, the rows read as a stat tile,
 * what stops it (or only warns), and behind "Show figures" the exact amount per kind and each
 * count by reason. A reading is never stored; these figures are on screen only, and no cell of
 * the file is shown (an unmapped Type's wording is the one exception, under the Type column rule).
 */
export function ReportView({ report, targetTitle }: { report: ImportProfileReport; targetTitle: string }) {
  return (
    <ViewCard
      title="What this profile reads"
      headline={reportHeadline(report, targetTitle)}
      figures={<ReportFigures report={report} />}
      figuresName="what the profile reads"
    >
      <div className="flex flex-col gap-3" data-testid="import-report">
        <StatTile
          flat
          label="Rows read"
          hero={report.read}
          supporting={[
            { label: "Skipped", value: sumOf(report.skipped) },
            { label: "Could not be read", value: sumOf(report.errored) },
          ]}
        />
        {report.blocking.length > 0 && (
          <div role="alert" className="flex flex-col gap-1 text-sm text-warning">
            <p className="font-medium">It cannot be activated yet:</p>
            <ul className="list-disc pl-5">
              {report.blocking.map((code) => (
                <li key={code}>{BLOCKING_TEXT[code] ?? code}</li>
              ))}
            </ul>
          </div>
        )}
        {report.missing_headers.length > 0 && (
          <p className="text-sm text-warning">
            The file's first row does not have exactly once: {report.missing_headers.map((h) => `"${h}"`).join(", ")}.
          </p>
        )}
        {report.unmapped_types.length > 0 && (
          <div className="text-sm">
            <p className="font-medium">Types in the file that the profile does not map or skip</p>
            <ul aria-label="Unmapped types" className="list-disc pl-5 text-muted-foreground">
              {report.unmapped_types.map((u) => (
                <li key={u.shown}>
                  {u.shown} ({u.rows} {u.rows === 1 ? "row" : "rows"})
                </li>
              ))}
            </ul>
          </div>
        )}
        {report.warnings.length > 0 && (
          <ul aria-label="Warnings" className="flex flex-col gap-1 text-sm text-muted-foreground">
            {report.warnings.map((code) => (
              <li key={code} className="flex items-start gap-1.5">
                <TriangleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0 text-warning" />
                {WARNING_TEXT[code] ?? code}
              </li>
            ))}
          </ul>
        )}
        {report.not_a_balance && <p className="text-sm text-muted-foreground">{report.not_a_balance}</p>}
      </div>
    </ViewCard>
  );
}

function ReportFigures({ report }: { report: ImportProfileReport }) {
  const counts = (label: string, values: Record<string, number>, words: Record<string, string>) => {
    const rows = Object.entries(values);
    return (
      rows.length > 0 && (
        <Table aria-label={label}>
          <TableHeader>
            <TableRow>
              <TableHead>{label}</TableHead>
              <TableHead className="text-right">Rows</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map(([reason, n]) => (
              <TableRow key={reason}>
                <TableCell>{words[reason] ?? reason}</TableCell>
                <TableCell className="text-right tabular-nums">{n}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )
    );
  };
  return (
    <div className="flex flex-col gap-4">
      <Table aria-label="Total per kind">
        <TableHeader>
          <TableRow>
            <TableHead>Kind</TableHead>
            <TableHead className="text-right">Rows</TableHead>
            <TableHead className="text-right">Total</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {report.kinds.map((k) => (
            <TableRow key={k.kind}>
              <TableCell>{kindName(k.kind)}</TableCell>
              <TableCell className="text-right tabular-nums">{k.rows}</TableCell>
              <TableCell className="text-right">
                <Money amount={k.total.amount} currency={k.total.currency} />
              </TableCell>
            </TableRow>
          ))}
          {report.kinds.length === 0 && (
            <TableRow>
              <TableCell colSpan={3} className="text-muted-foreground">
                No row was read.
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
      {counts("Skipped", report.skipped, SKIP_TEXT)}
      {counts("Could not be read", report.errored, ERROR_TEXT)}
      {report.dated_rows > 0 && (
        <p className="text-sm text-muted-foreground">
          {report.dated_rows} {report.dated_rows === 1 ? "row has" : "rows have"} a date; Coverage runs from the
          earliest to the latest of them, skipped rows included.
        </p>
      )}
    </div>
  );
}

/** How it reads the file, behind a disclosure: the header it recognises, its columns and its Types. */
export function DefinitionView({ profile }: { profile: ImportProfileDetail }) {
  return (
    <details className="rounded-md border p-3">
      <summary className="cursor-pointer text-sm font-medium">Show how it reads each column</summary>
      <div className="mt-3 flex flex-col gap-3">
        <p className="text-sm text-muted-foreground">
          A file is recognised when its first non-blank row has every one of:{" "}
          {profile.recognise.map((c) => `"${c}"`).join(", ")}. Columns are found by their header, never by position.
          Amounts are in {profile.currency}.
        </p>
        <Table aria-label="Columns it reads">
          <TableHeader>
            <TableRow>
              <TableHead>Field</TableHead>
              <TableHead>Column header</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {profile.columns.map((c) => (
              <TableRow key={c.field}>
                <TableCell>{c.field}</TableCell>
                <TableCell className="text-muted-foreground">{c.header}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <Table aria-label="Types it maps">
          <TableHeader>
            <TableRow>
              <TableHead>A row whose Type is</TableHead>
              <TableHead>is read as</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {profile.types.map((t) => (
              <TableRow key={t.wording}>
                <TableCell>{t.wording}</TableCell>
                <TableCell>{kindName(t.kind)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <p className="text-sm text-muted-foreground">
          Skipped and counted: {profile.skip_rules.length ? profile.skip_rules.join(", ") : "nothing by rule"}
          {profile.skip_types.length ? `; rows of Type ${profile.skip_types.map((t) => `"${t}"`).join(", ")}` : ""}.
        </p>
      </div>
    </details>
  );
}

export function SnapshotCard({ profile }: { profile: ImportProfileDetail }) {
  const s = profile.test_snapshot;
  if (!s) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Test when saved</CardTitle>
      </CardHeader>
      <CardContent className="text-sm text-muted-foreground">
        {s.read} {s.read === 1 ? "row" : "rows"} read, {sumOf(s.skipped)} skipped, {sumOf(s.errored)} that could not be
        read. Only these counts are kept, never an amount, a date or a cell from the file.
      </CardContent>
    </Card>
  );
}
