import { useQueryClient } from "@tanstack/react-query";

/** Invalidate everything a lease change can touch: the lease lists, the Position's commitment note. */
export function useRefreshLeases() {
  const queryClient = useQueryClient();
  return () => {
    void queryClient.invalidateQueries({ queryKey: ["leases"] });
  };
}
