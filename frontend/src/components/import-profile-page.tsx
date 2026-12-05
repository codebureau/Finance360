import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowLeft, MoreHorizontal } from "lucide-react";
import { useState } from "react";

import { Fact, JsonView, StatusBadge } from "@/components/document-profile-parts";
import { FieldMessage, GeneralError } from "@/components/form-fields";
import { DefinitionView, ReportView, SnapshotCard } from "@/components/import-profile-parts";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { PageHeader } from "@/components/ui/page-header";
import { SOURCE_TEXT } from "@/lib/document-profiles";
import {
  activateImportProfile,
  fetchImportProfile,
  fetchShippedImportProfile,
  IMPORT_PROFILES_KEY,
  retireImportProfile,
  reviewImportProfile,
  type ImportProfileDetail,
} from "@/lib/import-profiles";

function BackLink() {
  return (
    <Link
      to="/settings/import-profiles"
      className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
    >
      <ArrowLeft size={14} aria-hidden />
      Import profiles
    </Link>
  );
}

/** Errors an action can return, beside the action. */
function Problems({ error }: { error: unknown }) {
  return (
    <div role="alert" className="flex flex-col gap-1">
      <FieldMessage error={error} field="profile" />
      <FieldMessage error={error} field="document" />
      <FieldMessage error={error} field="status" />
      <GeneralError error={error} />
    </div>
  );
}

function RetireDialog({
  profile,
  open,
  onOpenChange,
  onDone,
}: {
  profile: ImportProfileDetail;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onDone: () => void;
}) {
  const retire = useMutation({
    mutationFn: () => retireImportProfile(profile.id as number),
    onSuccess: () => {
      onOpenChange(false);
      onDone();
    },
  });
  const active = profile.status === "active";
  return (
    <AlertDialog
      open={open}
      onOpenChange={(next) => {
        if (!next) retire.reset();
        onOpenChange(next);
      }}
    >
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>
            Retire {profile.title} v{profile.version}?
          </AlertDialogTitle>
          <AlertDialogDescription>
            {active
              ? "It stops reading files straight away. If a shipped profile has the same key, that one reads again. Imports already staged or committed keep the profile and version they were read with. "
              : "It is never switched on. "}
            A retired profile cannot be activated again; have a new version proposed instead. The change is recorded in
            the Audit trail.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <Problems error={retire.error} />
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            disabled={retire.isPending}
            onClick={(e) => {
              e.preventDefault(); // stay open until the server accepts, so errors show here
              retire.mutate();
            }}
          >
            Retire profile
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function SavedProfile({ profile }: { profile: ImportProfileDetail }) {
  const id = profile.id as number;
  const client = useQueryClient();
  const [retiring, setRetiring] = useState(false);
  const live = profile.status === "proposed" || profile.status === "active";
  const review = useQuery({
    queryKey: [...IMPORT_PROFILES_KEY, id, "review"],
    queryFn: () => reviewImportProfile(id),
    enabled: live && profile.test_file !== null,
    retry: false,
  });
  const refresh = () => {
    void client.invalidateQueries({ queryKey: IMPORT_PROFILES_KEY });
  };
  const activate = useMutation({ mutationFn: () => activateImportProfile(id), onSuccess: refresh });
  const claimed = review.data?.also_claimed_by ?? activate.data?.also_claimed_by ?? [];
  const canActivate = profile.status === "proposed" && review.data?.report.acceptable === true;

  return (
    <div className="flex flex-col gap-1">
      <BackLink />
      <PageHeader
        title={profile.title}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs">
              {profile.key} · v{profile.version}
            </span>
            <StatusBadge status={profile.status} />
          </span>
        }
        action={
          live && (
            <div className="flex items-center gap-2">
              {profile.status === "proposed" && (
                <Button disabled={!canActivate || activate.isPending} onClick={() => activate.mutate()}>
                  Activate profile
                </Button>
              )}
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button variant="outline" aria-label="More actions" className="px-2">
                    <MoreHorizontal size={16} aria-hidden />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent>
                  <DropdownMenuItem destructive onSelect={() => setRetiring(true)}>
                    Retire profile
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          )
        }
      />
      <div className="flex max-w-3xl flex-col gap-6">
        {live &&
          (profile.test_file === null ? (
            <p role="alert" className="text-sm text-warning">
              The file this profile was tested on is no longer in the Library, so it cannot be tested again.
              {profile.status === "proposed" ? " It cannot be activated; retire it." : ""}
            </p>
          ) : (
            <>
              {review.isPending && <p className="text-sm text-muted-foreground">Reading&hellip;</p>}
              {review.isError && <Problems error={review.error} />}
              {review.data && <ReportView report={review.data.report} targetTitle={profile.target_title} />}
            </>
          ))}
        {claimed.length > 0 && (
          <p role="status" className="text-sm text-warning" data-testid="double-claim">
            Another active profile also recognises this file: {claimed.join(", ")}. A file is read by the one profile
            its Import source names; a first Import with several asks you to pick.
          </p>
        )}
        {activate.data && (
          <p role="status" className="text-sm">
            Activated. It reads files from now on.
          </p>
        )}
        <Problems error={activate.error} />

        <Card>
          <CardHeader>
            <CardTitle>Details</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Fact label="Reads as">{profile.target_title}</Fact>
              <Fact label="Source">{SOURCE_TEXT[profile.source] ?? profile.source}</Fact>
              <Fact label="Saved by">{profile.proposed_by}</Fact>
              <Fact label="Saved">{profile.created_at?.slice(0, 10)}</Fact>
              {profile.activated_at && <Fact label="Activated">{profile.activated_at.slice(0, 10)}</Fact>}
              {profile.ended_at && (
                <Fact label="Retired">
                  {profile.ended_at.slice(0, 10)}
                  {profile.ended_reason === "replaced" ? " (replaced by a newer version)" : ""}
                </Fact>
              )}
              <Fact label="Tested on">
                {profile.test_file ? (
                  <Link
                    to="/library/$documentId"
                    params={{ documentId: String(profile.test_file.id) }}
                    className="text-primary underline underline-offset-4"
                  >
                    {profile.test_file.file_name}
                  </Link>
                ) : (
                  "A file that is no longer in the Library"
                )}
              </Fact>
            </dl>
            {profile.failure && (
              <p role="alert" className="text-sm text-warning">
                Failed to load: {profile.failure} It is not reading files. Retire it, then have a corrected version
                proposed.
              </p>
            )}
            {profile.overrides_shipped && (
              <p className="text-sm text-muted-foreground">
                It replaces the shipped profile with the same key while it is active.
              </p>
            )}
            <p>
              <Link
                to="/audit"
                search={{ entity_type: "document_profile", entity_id: id }}
                className="text-sm text-primary underline underline-offset-4"
              >
                History in the Audit trail
              </Link>
            </p>
          </CardContent>
        </Card>
        <SnapshotCard profile={profile} />
        <DefinitionView profile={profile} />
        <JsonView json={profile.profile_json} />
      </div>
      <RetireDialog profile={profile} open={retiring} onOpenChange={setRetiring} onDone={refresh} />
    </div>
  );
}

function Loading() {
  return (
    <div className="flex flex-col gap-1">
      <BackLink />
      <p className="text-sm text-muted-foreground">Loading&hellip;</p>
    </div>
  );
}

function Failed() {
  return (
    <div className="flex flex-col gap-1">
      <BackLink />
      <p role="alert" className="text-sm text-destructive">
        Couldn&apos;t load this Import profile.
      </p>
    </div>
  );
}

/** A saved profile at `/settings/import-profiles/$profileId`. */
export function ImportProfilePage({ profileId }: { profileId: string }) {
  const id = Number(profileId);
  const profile = useQuery({
    queryKey: [...IMPORT_PROFILES_KEY, id],
    queryFn: () => fetchImportProfile(id),
    enabled: Number.isInteger(id),
  });
  if (profile.isPending) return <Loading />;
  if (profile.isError || !profile.data) return <Failed />;
  return <SavedProfile profile={profile.data} />;
}

/** A shipped profile at `/settings/import-profiles/shipped/$key`: read-only. */
export function ShippedImportProfilePage({ profileKey }: { profileKey: string }) {
  const profile = useQuery({
    queryKey: [...IMPORT_PROFILES_KEY, "shipped", profileKey],
    queryFn: () => fetchShippedImportProfile(profileKey),
  });
  if (profile.isPending) return <Loading />;
  if (profile.isError || !profile.data) return <Failed />;
  const p = profile.data;
  return (
    <div className="flex max-w-3xl flex-col gap-4">
      <BackLink />
      <PageHeader
        title={p.title}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-xs">
              {p.key} · v{p.version}
            </span>
            <StatusBadge status={p.status} />
          </span>
        }
      />
      <Card>
        <CardHeader>
          <CardTitle>Details</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Fact label="Reads as">{p.target_title}</Fact>
            <Fact label="Source">{SOURCE_TEXT[p.source] ?? p.source}</Fact>
          </dl>
          <p className="text-sm text-muted-foreground">
            This profile ships with Finance360 as an invented example and is read-only. It changes only in a release.
            {p.overridden ? " A saved profile with the same key replaces it while that one is active." : ""}
          </p>
        </CardContent>
      </Card>
      <DefinitionView profile={p} />
      <JsonView json={p.profile_json} />
    </div>
  );
}
