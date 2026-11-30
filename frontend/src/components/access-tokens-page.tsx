import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { ArrowLeft, MoreHorizontal } from "lucide-react";
import { useRef, useState } from "react";

import { FieldMessage, GeneralError, inputClass } from "@/components/form-fields";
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
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { PageHeader } from "@/components/ui/page-header";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import {
  createToken,
  DEFAULT_DAYS,
  fetchTokens,
  formatDay,
  formatWhen,
  MAX_DAYS,
  revokeToken,
  STATUS,
  TOKENS_KEY,
  type AccessToken,
  type CreatedAccessToken,
} from "@/lib/access-tokens";
import { fetchHousehold } from "@/lib/household";

const DEFAULT_TIME_ZONE = "Australia/Melbourne";

/** The token, once. It is held in this component's state only and gone when the dialog closes. */
function ShownOnce({ created, onDone }: { created: CreatedAccessToken; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(created.token);
      setCopied(true);
    } catch {
      setCopied(false); // the token is selectable below, so it can still be copied by hand
    }
  };
  return (
    <>
      <DialogHeader>
        <DialogTitle>Copy your Access token now</DialogTitle>
        <DialogDescription>
          This is the only time it is shown. Finance360 keeps only a fingerprint, so a lost token cannot be shown again:
          revoke it and create another.
        </DialogDescription>
      </DialogHeader>
      <p className="rounded-md border border-border bg-muted p-3 font-mono text-sm break-all select-all" data-testid="new-token">
        {created.token}
      </p>
      <p className="text-sm text-muted-foreground">
        Put it in an environment variable on the machine that will use it; never in a file you commit.{" "}
        <Link to="/guide/library" className="text-primary underline underline-offset-4">
          How to connect a client
        </Link>
      </p>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={() => void copy()}>
          {copied ? "Copied" : "Copy Access token"}
        </Button>
        <Button type="button" onClick={onDone}>
          Done
        </Button>
      </DialogFooter>
    </>
  );
}

function CreateForm({ onCreated }: { onCreated: (created: CreatedAccessToken) => void }) {
  const [label, setLabel] = useState("");
  const [days, setDays] = useState(String(DEFAULT_DAYS));
  const create = useMutation({
    mutationFn: () => createToken(label, Number(days)),
    onSuccess: onCreated,
  });
  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <DialogHeader>
        <DialogTitle>Create an Access token</DialogTitle>
        <DialogDescription>
          Lets an MCP client on your machine read how documents are read (the forms, the profile format and the
          profiles), list your Library documents and read one document's words, masked, to try a profile on it. Reading
          a document sends its words to the client's AI provider, under your account. It cannot change anything.
        </DialogDescription>
      </DialogHeader>
      <label className="flex flex-col gap-1 text-sm">
        What is it for?
        <input
          className={inputClass}
          value={label}
          maxLength={80}
          placeholder="Laptop, Claude Code"
          onChange={(e) => setLabel(e.target.value)}
        />
        <FieldMessage error={create.error} field="label" />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        Expires after (days)
        <input
          className={inputClass}
          inputMode="numeric"
          value={days}
          onChange={(e) => setDays(e.target.value)}
        />
        <span className="text-xs text-muted-foreground">
          {DEFAULT_DAYS} by default, at most {MAX_DAYS}.
        </span>
        <FieldMessage error={create.error} field="days" />
      </label>
      <GeneralError error={create.error} />
      <DialogFooter>
        <DialogClose asChild>
          <Button type="button" variant="outline">
            Cancel
          </Button>
        </DialogClose>
        <Button type="submit" disabled={create.isPending}>
          Create Access token
        </Button>
      </DialogFooter>
    </form>
  );
}

function CreateDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const client = useQueryClient();
  const [created, setCreated] = useState<CreatedAccessToken | null>(null);
  const close = (next: boolean) => {
    if (!next) setCreated(null); // the token leaves memory with the dialog
    onOpenChange(next);
  };
  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent>
        {created ? (
          <ShownOnce created={created} onDone={() => close(false)} />
        ) : (
          <CreateForm
            onCreated={(token) => {
              setCreated(token);
              void client.invalidateQueries({ queryKey: TOKENS_KEY });
            }}
          />
        )}
      </DialogContent>
    </Dialog>
  );
}

function RevokeDialog({
  token,
  onOpenChange,
  onCloseAutoFocus,
}: {
  token: AccessToken | null;
  onOpenChange: (open: boolean) => void;
  onCloseAutoFocus: (event: Event) => void;
}) {
  const client = useQueryClient();
  const revoke = useMutation({
    mutationFn: (id: number) => revokeToken(id),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: TOKENS_KEY });
      onOpenChange(false);
    },
  });
  return (
    <AlertDialog
      open={token !== null}
      onOpenChange={(next) => {
        if (!next) revoke.reset();
        onOpenChange(next);
      }}
    >
      <AlertDialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <AlertDialogHeader>
          <AlertDialogTitle>Revoke Access token &ldquo;{token?.label}&rdquo;?</AlertDialogTitle>
          <AlertDialogDescription>
            The next call it makes is refused, and it cannot be switched on again: create a new token instead. The
            change is recorded in the Audit trail.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <GeneralError error={revoke.error} />
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction
            disabled={revoke.isPending}
            onClick={(e) => {
              e.preventDefault(); // stay open until the server accepts, so an error shows here
              if (token) revoke.mutate(token.id);
            }}
          >
            Revoke Access token
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}

function TokenRow({
  token,
  timeZone,
  onRevoke,
}: {
  token: AccessToken;
  timeZone: string;
  onRevoke: (token: AccessToken, trigger: HTMLButtonElement | null) => void;
}) {
  const status = STATUS[token.status] ?? { label: token.status, variant: "closed" as const };
  const menuRef = useRef<HTMLButtonElement>(null);
  return (
    <TableRow>
      <TableCell className="align-top whitespace-normal">
        <span className="block font-medium break-words">{token.label}</span>
        <span className="block font-mono text-xs text-muted-foreground">{token.prefix}&hellip;</span>
        <span className="block text-xs text-muted-foreground">
          {token.status === "revoked" && token.revoked_at
            ? `Revoked ${formatDay(token.revoked_at, timeZone)}`
            : `${token.status === "expired" ? "Expired" : "Expires"} ${formatDay(token.expires_at, timeZone)}`}
          {" · "}
          {token.last_used_at ? `Last used ${formatWhen(token.last_used_at, timeZone)}` : "Never used"}
        </span>
      </TableCell>
      <TableCell className="align-top">
        <Badge variant={status.variant}>{status.label}</Badge>
      </TableCell>
      <TableCell className="w-10 align-top">
        {token.status !== "revoked" && (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button ref={menuRef} variant="ghost" className="px-2" aria-label={`Actions for ${token.label}`}>
                <MoreHorizontal size={16} />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuItem destructive onSelect={() => onRevoke(token, menuRef.current)}>
                Revoke Access token
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        )}
      </TableCell>
    </TableRow>
  );
}

/**
 * Settings → Access tokens (ADR-0027): the bearer tokens an MCP client uses to read how documents
 * are read. A list is the task here, so the table is open. A token is shown once, when created.
 */
export function AccessTokensPage() {
  const tokens = useQuery({ queryKey: TOKENS_KEY, queryFn: fetchTokens });
  const household = useQuery({ queryKey: ["household"], queryFn: fetchHousehold });
  const timeZone = household.data?.time_zone ?? DEFAULT_TIME_ZONE;
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<AccessToken | null>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <Link to="/settings" className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft size={14} aria-hidden />
        Settings
      </Link>
      <PageHeader
        title="Access tokens"
        description={
          <>
            A token lets an MCP client on your machine, such as Claude Code, read how documents are read and read a
            document&apos;s words (masked, five pages at a time). Those words go to the client&apos;s AI provider, under your
            account. It cannot change anything, and it works nowhere else in Finance360.{" "}
            <Link to="/guide/library" className="text-primary underline underline-offset-4">
              About Access tokens
            </Link>
          </>
        }
        action={<Button onClick={() => setCreating(true)}>Create Access token</Button>}
      />
      {tokens.isPending && <p className="text-sm text-muted-foreground">Loading&hellip;</p>}
      {tokens.isError && (
        <p role="alert" className="text-sm text-destructive">
          Couldn&apos;t load the Access tokens.
        </p>
      )}
      {tokens.data && tokens.data.length === 0 && (
        <p className="text-sm text-muted-foreground">
          No Access tokens yet. With none, the MCP connection is off: nothing can connect.
        </p>
      )}
      {tokens.data && tokens.data.length > 0 && (
        <Table aria-label="Access tokens">
          <TableHeader>
            <TableRow>
              <TableHead>Access token</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="w-10">
                <span className="sr-only">Actions</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {tokens.data.map((t) => (
              <TokenRow
                key={t.id}
                token={t}
                timeZone={timeZone}
                onRevoke={(token, button) => {
                  trigger.current = button;
                  setRevoking(token);
                }}
              />
            ))}
          </TableBody>
        </Table>
      )}
      <CreateDialog open={creating} onOpenChange={setCreating} />
      <RevokeDialog
        token={revoking}
        onOpenChange={(open) => {
          if (!open) setRevoking(null);
        }}
        onCloseAutoFocus={(e) => {
          // Opened from a menu item, so hand focus back to the menu button.
          e.preventDefault();
          trigger.current?.focus();
        }}
      />
    </div>
  );
}
