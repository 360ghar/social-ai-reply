"use client";

import { useEffect, useState } from "react";
import { ChevronDown, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { PlatformIcon } from "@/components/shared/platform-icon";
import { cn } from "@/lib/utils";

const PLATFORMS = [
  { id: "reddit", label: "Reddit" },
  { id: "hackernews", label: "Hacker News" },
  { id: "github", label: "GitHub" },
  { id: "indiehackers", label: "IndieHackers" },
  { id: "twitter", label: "Twitter / X" },
  { id: "linkedin", label: "LinkedIn" },
  { id: "instagram", label: "Instagram" },
] as const;

interface ScanPlatformPickerProps {
  onScan: (platforms: string[]) => void;
  disabled?: boolean;
  scanning?: boolean;
  /** While true, platform availability has not been verified yet — block
   *  starting a scan so we never run with unverified sources. */
  availabilityLoading?: boolean;
  /** Platforms the backend cannot scan with the current config, keyed by id.
   *  The value is a tooltip/reason shown in place of the checkbox. */
  unavailablePlatforms?: Record<string, string>;
}

export function ScanPlatformPicker({
  onScan,
  disabled,
  scanning,
  availabilityLoading,
  unavailablePlatforms = {},
}: ScanPlatformPickerProps) {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState<Set<string>>(() => new Set(PLATFORMS.map((platform) => platform.id)));

  // Drop any platform that becomes unavailable (e.g. Twitter when no RapidAPI
  // key) so we never start a scan that would silently return zero results.
  useEffect(() => {
    setSelected((prev) => {
      const unavailable = new Set(Object.keys(unavailablePlatforms));
      if ([...unavailable].every((id) => !prev.has(id))) {
        return prev;
      }
      const next = new Set(prev);
      for (const id of unavailable) {
        next.delete(id);
      }
      return next;
    });
  }, [unavailablePlatforms]);

  const selectablePlatforms = PLATFORMS.filter((platform) => !(platform.id in unavailablePlatforms));
  const allSelected = selected.size === selectablePlatforms.length;
  const noneSelected = selected.size === 0;

  function togglePlatform(id: string) {
    if (id in unavailablePlatforms) {
      return;
    }
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }

  function toggleAll() {
    if (allSelected) {
      setSelected(new Set());
    } else {
      setSelected(new Set(selectablePlatforms.map((p) => p.id)));
    }
  }

  function handleStartScan() {
    const platforms = Array.from(selected);
    setOpen(false);
    onScan(platforms);
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        disabled={disabled || scanning || availabilityLoading}
        className={cn(
          "inline-flex min-h-9 items-center justify-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground shadow-sm",
          "hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
          "disabled:pointer-events-none disabled:opacity-50"
        )}
      >
        {availabilityLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : scanning ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
        {availabilityLoading ? "Checking sources" : "Run scan"}
        <ChevronDown className="h-4 w-4" />
      </PopoverTrigger>

      <PopoverContent align="end" className="w-64 p-0">
        {/* All sources toggle */}
        <label
          className={cn(
            "flex cursor-pointer items-center gap-3 border-b px-4 py-2.5 text-sm font-medium",
            "hover:bg-muted/50 transition-colors"
          )}
        >
          <input
            type="checkbox"
            checked={allSelected}
            ref={(el) => {
              if (el) el.indeterminate = !allSelected && !noneSelected;
            }}
            onChange={toggleAll}
            className="h-4 w-4 rounded border-border accent-primary"
          />
          All sources
        </label>

        {/* Individual platform rows */}
        <div className="py-1">
          {PLATFORMS.map((platform) => {
            const unavailableReason = unavailablePlatforms[platform.id];
            const isUnavailable = Boolean(unavailableReason);
            return (
              <label
                key={platform.id}
                title={unavailableReason}
                className={cn(
                  "flex items-center gap-3 px-4 py-2 text-sm",
                  isUnavailable
                    ? "cursor-not-allowed opacity-50"
                    : "cursor-pointer hover:bg-muted/50 transition-colors"
                )}
              >
                <input
                  type="checkbox"
                  checked={selected.has(platform.id)}
                  disabled={isUnavailable}
                  onChange={() => togglePlatform(platform.id)}
                  className="h-4 w-4 rounded border-border accent-primary"
                />
                <PlatformIcon platform={platform.id} className="shrink-0" />
                <span>{platform.label}</span>
                {isUnavailable ? (
                  <span className="ml-auto truncate text-[11px] text-muted-foreground">{unavailableReason}</span>
                ) : null}
              </label>
            );
          })}
        </div>

        {/* Start scan button */}
        <div className="border-t px-4 py-3">
          <Button
            size="sm"
            className="w-full"
            disabled={noneSelected || availabilityLoading}
            onClick={handleStartScan}
          >
            {availabilityLoading ? "Checking availability…" : "Start scan"}
            {!availabilityLoading && selected.size > 0 && (
              <span className="ml-1.5 text-xs opacity-80">
                ({selected.size} platform{selected.size !== 1 ? "s" : ""})
              </span>
            )}
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}
