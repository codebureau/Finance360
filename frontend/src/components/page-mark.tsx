import { canJumpToPage } from "@/components/document-frame";
import { Button } from "@/components/ui/button";

/**
 * The page a figure was read from, beside the figure (ADR-0026 section 5): a link that opens the
 * PDF there where the browser can, else only the label. Shared by every form that is pre-filled.
 */
export function PageMark({ page, onShow }: { page: number; onShow: (page: number) => void }) {
  if (page <= 0) return null;
  return canJumpToPage() ? (
    <Button
      type="button"
      variant="link"
      className="text-xs underline"
      aria-label={`Show page ${page} of the PDF`}
      onClick={() => onShow(page)}
    >
      page {page}
    </Button>
  ) : (
    <span className="text-xs text-muted-foreground">page {page}</span>
  );
}
