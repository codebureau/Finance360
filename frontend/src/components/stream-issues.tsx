import { Link } from "@tanstack/react-router";

import { Badge } from "@/components/ui/badge";
import { ISSUE_KIND_WORD, orderedIssues } from "@/lib/exposure-rollup";
import type { LookThrough } from "@/lib/exposure";

/**
 * The Stream issues behind a Not analysed Account, one line each: the kind word, what is wrong, and a
 * link to where it is fixed. Shared by the Exposure card and the Account's look-through, so the same
 * Account reads the same in both (the prose is the API's, built from the same structure).
 */
export function StreamIssues({ issues, label }: { issues: LookThrough["issues"]; label: string }) {
  return (
    <ul aria-label={label} className="flex flex-col gap-1">
      {orderedIssues(issues).map((i) => (
        <li key={i.stream} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
          <Badge variant={i.kind === "missing" ? "flagged" : "stale"}>{ISSUE_KIND_WORD[i.kind]}</Badge>
          <span className="min-w-0 break-words">{i.message}</span>
          <Link to={i.link} className="font-medium underline">
            Add an Import
          </Link>
        </li>
      ))}
    </ul>
  );
}
