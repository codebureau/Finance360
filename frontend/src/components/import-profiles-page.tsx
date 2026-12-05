import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { ArrowLeft } from "lucide-react";

import { StatusBadge } from "@/components/document-profile-parts";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { SOURCE_TEXT } from "@/lib/document-profiles";
import { fetchImportProfiles, IMPORT_PROFILES_KEY, type ImportProfileSummary } from "@/lib/import-profiles";

function ProfileRow({ profile }: { profile: ImportProfileSummary }) {
  const navigate = useNavigate();
  const open = () =>
    profile.id === null
      ? navigate({ to: "/settings/import-profiles/shipped/$key", params: { key: profile.key } })
      : navigate({ to: "/settings/import-profiles/$profileId", params: { profileId: String(profile.id) } });
  const title = (
    <>
      {profile.title}
      <span className="block font-mono text-xs font-normal text-muted-foreground no-underline">
        {profile.key} · v{profile.version}
      </span>
    </>
  );
  const className = "font-medium text-primary underline underline-offset-4";
  return (
    <TableRow
      className="cursor-pointer"
      onClick={(e) => {
        if ((e.target as HTMLElement).closest("a")) return; // the title is a real link
        void open();
      }}
    >
      <TableCell className="align-top">
        {profile.id === null ? (
          <Link to="/settings/import-profiles/shipped/$key" params={{ key: profile.key }} className={className}>
            {title}
          </Link>
        ) : (
          <Link
            to="/settings/import-profiles/$profileId"
            params={{ profileId: String(profile.id) }}
            className={className}
          >
            {title}
          </Link>
        )}
        {profile.failure && (
          <p role="alert" className="mt-1 text-xs text-warning">
            {profile.failure}
          </p>
        )}
        {profile.overrides_shipped && (
          <p className="mt-1 text-xs text-muted-foreground">Replaces the shipped profile with this key.</p>
        )}
        {profile.overridden && (
          <p className="mt-1 text-xs text-muted-foreground">A saved profile replaces this one while it is active.</p>
        )}
      </TableCell>
      <TableCell className="hidden align-top sm:table-cell">{profile.target_title}</TableCell>
      <TableCell className="hidden align-top md:table-cell">{SOURCE_TEXT[profile.source] ?? profile.source}</TableCell>
      <TableCell className="align-top">
        <StatusBadge status={profile.status} />
      </TableCell>
    </TableRow>
  );
}

/**
 * Settings → Import profiles (ADR-0036): every layout of a column file Finance360 can read. The
 * ones that ship with the app are read-only; the ones proposed over MCP wait here, Proposed, until
 * the signed-in owner reviews and activates them.
 */
export function ImportProfilesPage() {
  const profiles = useQuery({ queryKey: IMPORT_PROFILES_KEY, queryFn: fetchImportProfiles });
  return (
    <div className="flex flex-col gap-4">
      <Link to="/settings" className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft size={14} aria-hidden />
        Settings
      </Link>
      <PageHeader
        title="Import profiles"
        description={
          <>
            How Finance360 reads one layout of a CSV export, such as a super fund&apos;s transactions. A new layout
            is proposed by an AI client over MCP and switched on here.{" "}
            <Link to="/guide/$slug" params={{ slug: "import-profiles" }} className="text-primary underline underline-offset-4">
              About Import profiles
            </Link>
          </>
        }
      />
      {profiles.isPending && <p className="text-sm text-muted-foreground">Loading&hellip;</p>}
      {profiles.isError && (
        <p role="alert" className="text-sm text-destructive">
          Couldn&apos;t load the Import profiles.
        </p>
      )}
      {profiles.data && (
        <Table aria-label="Import profiles">
          <TableHeader>
            <TableRow>
              <TableHead>Profile</TableHead>
              <TableHead className="hidden sm:table-cell">Reads as</TableHead>
              <TableHead className="hidden md:table-cell">Source</TableHead>
              <TableHead>Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {profiles.data.map((p) => (
              <ProfileRow key={`${p.id ?? "shipped"}-${p.key}-${p.version}`} profile={p} />
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  );
}
