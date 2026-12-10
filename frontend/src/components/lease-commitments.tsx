import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";

import { StatTile } from "@/components/stat-tile";
import { Money } from "@/components/ui/money";
import { longDate } from "@/lib/due-cards";
import { fetchLeases, residualTotal } from "@/lib/leases";

/**
 * The residual of each existing lease, beside the Position and never in it (ADR-0037 section 6,
 * view `position.lease-commitments`, shape `figure`: a stat tile). The vehicle belongs to the
 * lessor, so it is not an Account and the residual is a stated, dated commitment, not netted into
 * net worth. Shows nothing while there is no lease. Quotes are never listed.
 */
export function LeaseCommitments() {
  const leases = useQuery({ queryKey: ["leases"], queryFn: () => fetchLeases() });
  const rows = leases.data ?? [];
  if (rows.length === 0) return null;
  const next = [...rows].sort((a, b) => a.end_on.localeCompare(b.end_on))[0];
  return (
    <div data-testid="lease-commitments">
      <StatTile
        label="Stated commitments: lease residual"
        hero={<Money amount={residualTotal(rows)} />}
        headline="Not part of the net figure above. The vehicle belongs to the lessor, so it is not an Account; the residual falls due on the lease's end date."
        supporting={[
          { label: "Next due", value: longDate(next.end_on) },
          { label: rows.length === 1 ? "Lease" : "Leases", value: rows.length },
        ]}
      >
        <ul className="flex flex-col gap-1 text-sm">
          {rows.map((l) => (
            <li key={l.id}>
              <Link
                to="/income-streams/$streamId"
                params={{ streamId: String(l.income_stream_id) }}
                className="text-primary underline-offset-4 hover:underline"
              >
                {l.name}
              </Link>
              : <Money amount={l.residual} /> due {longDate(l.end_on)}
            </li>
          ))}
        </ul>
      </StatTile>
    </div>
  );
}
